# Architecture

## Overview

The tool takes one metric and one day and returns a verdict, a cause and a memo. Everything that produces a number is SQL or pandas. The LLM only turns the findings into sentences, and a checker verifies its numbers.

```mermaid
flowchart LR
    A["Raw CSV files"] --> B["scripts/build_*_db.py"]
    B --> C[("DuckDB: one sales table")]
    C --> D["metrics.py<br/>governed SQL metrics"]
    D --> E["detect.py<br/>baseline, drift, z-score"]
    C --> F["quality_checks.py<br/>6 data checks"]
    C --> G["decompose.py<br/>segments, orders vs basket"]
    E --> H["findings.py<br/>classify and build JSON"]
    F --> H
    G --> H
    H --> I["memo.py<br/>LLM or rule-based memo"]
    I --> J["faithfulness.py<br/>number check"]
    J --> K["Streamlit app"]
    H --> K
```

## Layers and files

| Layer | File | Job |
|---|---|---|
| Data build | `scripts/build_retail_db.py`, `scripts/build_pharmacy_db.py` | Load a CSV into DuckDB with the shared table layout |
| Metrics | `src/metrics.py` | One SQL definition per metric; the only place revenue, orders etc. are defined |
| Detection | `src/detect.py` | Baseline, drift, normal variation, z-score, known-event handling |
| Data checks | `src/quality_checks.py` | Six checks that run before any root-cause work |
| Drill-down | `src/decompose.py` | Which segments explain a change; orders vs revenue per order; segment scan |
| Findings | `src/findings.py` | Runs the steps in order, classifies the day, returns one JSON object |
| Memo | `src/memo.py` | Prompt, LLM call, rule-based memo, retry-then-fallback gate |
| Number check | `src/faithfulness.py` | Verifies every number and driver in a memo against the findings |
| App | `app/streamlit_app.py` | UI, demo scenarios, answer key |
| Evaluation | `eval/` | Incident injector, scoring, evaluation runners |
| Config | `config.yaml` | Thresholds, model name, known-event calendars |

## Data layer

Both datasets are mapped to one table called `sales`, so the whole pipeline runs unchanged on either.

| Column | Retail source | Pharmacy source |
|---|---|---|
| `sale_date`, `sale_time` | Date, Time | Date, Time |
| `store_id`, `city`, `region` | from Location (cities grouped into 4 regions) | constant "Pharmacy" |
| `category`, `item` | Category, Item | Category, DrugCode + Unit |
| `qty`, `unit_price` | Qty, Unit Price | Quantity, UnitPrice |
| `gross_sales`, `discounts`, `net_sales` | as exported | TotalPrice, 0, TotalPrice |
| `transaction_id` | Transaction ID | InvoiceNumber |
| `payment_method` | Payment Method | PaymentType |
| `device_name` | Device Name (Register 1, Register 2, iPad POS) | ShiftPeriod (stands in for device) |
| `customer_id` | Customer ID | empty |
| `event_type` | Payment or Refund | always Payment |

- Two database files: `data/processed/copilot.duckdb` (retail) and `data/processed/pharmacy.duckdb`.
- The databases are opened **read-only**. Incidents are planted in an **in-memory copy**, so the real data is never changed.
- The pharmacy table also has a `unit_name` column; the retail table does not.

## Metrics layer

All metrics are SQL strings in `src/metrics.py` and are unit-tested with hand-made rows.

| Metric | Definition |
|---|---|
| `revenue` | `SUM(net_sales)`, net of refunds (refunds are negative rows) |
| `orders` | distinct transaction IDs among payments |
| `units` | sum of quantity among payments |
| `average_order_value` | payment sales / orders |
| `refund_rate` | refund transactions / orders |
| `items_per_order` | units / orders |

`get_metric(con, metric, group_by, start_date, end_date)` returns one value per day (and per segment). Only a fixed list of columns can be used for grouping.

## Detection (`detect_changes`)

For a daily series:

1. **Baseline** = median of the same weekday over the previous 4 weeks.
2. **Change** = today / baseline - 1.
3. **Drift** = median change of the previous 7 days (known-event days left out). A seasonal ramp keeps moving; an outage does not.
4. **Adjusted change** = change - drift.
5. **Normal variation** = median absolute deviation of the adjusted change over the previous 56 days (known-event days left out). A robust measure, so a few extreme days do not inflate it.
6. **z-score** = adjusted change / normal variation.
7. **Flag** when `|z| >= 3` and `|adjusted change| >= 5%`.
8. **Known events** (`config.yaml`): a flag on a listed day is kept as `flagged_raw` but not as `flagged`.

Only past days are used for every estimate, so there is no look-ahead.

## Data checks (`run_all_checks`)

| Check | Fails when |
|---|---|
| duplicates | more than 3% of rows repeat the same transaction, time, store, item, quantity and amount (threshold calibrated on clean data, natural level about 0.9%) |
| missing_stores | a store that sold in the last 28 days has no rows today |
| price_outliers | more than 0.5% of lines are more than 50% away from the product's 28-day median price |
| null_values | a key column is empty, or the share of empty customer IDs moved by more than 15 points |
| row_consistency | a payment has a negative amount, a refund has a positive one, or net is not gross plus discounts |
| new_values | a category, payment method, device, store or event type appears that was absent for the last 28 days |

`missing_stores` is ignored on known-event days (stores close on holidays).

## Drill-down (`decompose.py`)

- **`decompose_by_segment`**: for each segment, value, baseline (same-weekday median), change and share of the total change. A segment is a **driver** if it explains at least 40% of the change and at least twice its normal share. Works for additive metrics only (revenue, orders, units).
- **`split_orders_vs_aov`**: revenue change = orders effect + revenue-per-order effect. The two parts add up exactly.
- **`scan_segments`**: used when the total looks normal. Each segment of region, category, payment method and device is compared with its own baseline. Alert if it fell at least 40 points more than the total did (65 points for segments under 10% of sales). Segments under 3% of sales are skipped.

## Classification (`build_findings`)

Evaluated in this order; the first match wins.

| Condition | Classification |
|---|---|
| any data check failed | `data_issue` |
| flagged on a known-event day | `known_event` |
| flagged | `business_change` |
| not flagged, but the segment scan found a collapsing segment | `business_change` |
| otherwise | `no_change` |

Confidence: `not_applicable` for no change or known event; `low` if no driver was found; `high` if `|z| >= 5`; otherwise `medium`.

## Findings JSON

One object per metric and day. Main fields: `metric`, `date`, `observed`, `baseline`, `expected_low`, `expected_high`, `pct_change`, `z_score`, `direction`, `known_event`, `flagged`, `classification`, `failed_checks`, `orders_vs_revenue_per_order`, `segment_alerts`, `segments` (top 3 per dimension), `drivers`, `derived` (order change in numbers and percent), `confidence`.

This object is the **only** input to the memo and the only source the number check accepts. Any number the memo needs, including differences, is computed here in code.

## Memo and number check

```mermaid
flowchart TD
    A["findings JSON"] --> B["LLM writes memo"]
    B --> C{"every number and driver<br/>found in findings?"}
    C -- yes --> D["show LLM memo"]
    C -- no --> E{"first attempt?"}
    E -- yes --> B
    E -- no --> F["show rule-based memo"]
    B -- "API error or cut-off answer" --> F
```

- The LLM sees only the findings, never raw transactions. Rules in the prompt: use only numbers from the JSON, never calculate, write dates as given, no guessing causes.
- **Number check**: normalises hidden characters and thousands separators, extracts every number, and accepts it only if it matches a number in the findings (as-is, absolute value, a fraction as a percent, "17.5K" style, or a date part) within 0.5%. For a business change, every driver must be named.
- The rule-based memo is built only from findings values, so it always passes the check.
- The check verifies numbers and named segments. It does not verify reasoning.

## Evaluation harness (`eval/`)

| Piece | Job |
|---|---|
| `inject_incidents.py` | Copies the data into memory, picks incident dates (not on event days or the 2 days after, at least 21 days apart), applies 10 incident types, writes the **hidden log** |
| `score.py` | Runs the tool on each incident day, compares the answer to the log, runs the baseline, picks clean days, checks them |
| `retail/run_incident_eval.py` | Detection, root cause, false alarms, baseline comparison, by incident type |
| `retail/run_memo_eval.py`, `run_gate_eval.py` | Memo accuracy and the retry-then-fallback gate |
| `pharmacy/run_pharmacy_eval.py` | Real-data run with nothing planted |
| `results/` | CSV and JSON outputs used in the README |

The 10 incident types: iPad POS outage, cash outage, regional drop, category stockout, 30% discount mistake (business); duplicated feed, missing store feed, 10x price error, customer IDs dropped, payment label renamed (data). Each has a known expected cause (a driver or a failed check).

The scoring code is the only place that reads the hidden log. Nothing in `src/` imports it.

## App (`app/streamlit_app.py`)

Sidebar: metric, day, scenario (real data or one of the 10 incidents), LLM on or off. "Investigate" runs `build_findings`, builds a chart (45 days before to 7 days after, with the baseline), runs the memo gate and the number check. For a planted scenario it shows an answer key. Planted worlds are cached in memory (two at most).

## Configuration (`config.yaml`)

`paths`, `duckdb.memory_limit`, `llm` (provider, model, delay between calls, retries), `seed`, `detection` (weeks back, history days, z threshold, minimum change, segment thresholds), `known_events` (retail calendar), `known_events_idn` (pharmacy calendar). Secrets live in `.env`, never in the repo.

## Design constraints

- **Read-only data.** Evaluation and the app never write to the real databases.
- **Reproducible.** Incident worlds are built from a seed.
- **Calculate in code, write with the model.**
- **Memory.** DuckDB is capped at 4 GB; the project runs on an 8 GB laptop.
- **Privacy.** Only aggregated findings leave the machine.

## Extending

- **New dataset:** write a build script that maps its columns to the `sales` layout, add a known-events list, calibrate data-check thresholds on the first period, test on later periods, then run the evaluation.
- **New incident type:** add it to `INCIDENT_TYPES` and `apply_incident` in `eval/inject_incidents.py` with its expected driver or check, and add a test.
- **New data check:** add a function in `src/quality_checks.py`, register it in `run_all_checks`, and test it with hand-made rows.
- **Another LLM:** change `call_llm` in `src/memo.py` and `llm` in `config.yaml`.