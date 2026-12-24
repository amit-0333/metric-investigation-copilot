# Metric Investigation Copilot

When a business metric moves, this tool answers three questions: **is the change real, what caused it, and what should we do?** It checks the data before it blames the business, finds which stores, products or payment methods explain the change, and writes a short decision memo. Every number in the memo comes from SQL, and an automatic check rejects any memo that contains a number the data does not support.

Built with Python, DuckDB, pandas and Streamlit. 55 automated tests.

## Demo

Normal day, and a known holiday (Black Friday) that is expected, not an alarm:

![No unusual change](docs/screenshots/01-no-change.png)
![Known event](docs/screenshots/02-known-event.png)

A planted iPad POS outage: detected, with the drop, the expected range and the chart:

![Business change](docs/screenshots/03-business-change.png)

The driver (`device_name = iPad POS`) and the split between fewer orders and smaller baskets:

![Drivers and split](docs/screenshots/04-drivers-and-split.png)

The memo, the number check, and the answer key from the planted incident:

![Memo and check](docs/screenshots/05-memo-and-check.png)

A data problem (duplicated feed) is reported as a data issue, not as a business change. A discount mistake shows up as a revenue-per-order problem while orders stay the same:

![Data issue](docs/screenshots/06-data-issue.png)
![Revenue per order](docs/screenshots/07-revenue-per-order.png)

## Results

### 1. Finding planted incidents (synthetic retail data)

I planted **100 incidents** (10 types, 2 per type, in 5 fresh random worlds) and recorded the true cause in a hidden log that the tool never reads. I also checked **500 clean days** for false alarms.

| | This tool | Simple baseline* |
|---|---|---|
| Incidents detected | **98 / 100** | 61 / 100 |
| Root cause named correctly | **97 / 100** | cannot name causes |
| Data problem vs business change labelled correctly (of those detected) | **98 / 98** | cannot tell |
| False alarms on clean days | **12 / 500 (2.4%)** | 105 / 500 (21.0%) |
| Median detection delay | 0 days (caught on day 1) | |
| Time per investigation | about 0.5 seconds | |

\*Baseline: compare each day with the median of the same weekday over the previous 4 weeks, alert at a 15% difference. No holiday calendar, no data checks, no drill-down.

| Incident type | Detected | Root cause correct | Baseline detected |
|---|---|---|---|
| iPad POS outage | 10 / 10 | 10 / 10 | 10 / 10 |
| Cash payments outage | 10 / 10 | 10 / 10 | 9 / 10 |
| Regional order drop (60% of orders) | 10 / 10 | 9 / 10 | 6 / 10 |
| Category stockout | 10 / 10 | 10 / 10 | 6 / 10 |
| 30% discount misconfiguration | 8 / 10 | 8 / 10 | 10 / 10 |
| Duplicated feed (20% of rows) | 10 / 10 | 10 / 10 | 8 / 10 |
| One store's feed missing | 10 / 10 | 10 / 10 | 2 / 10 |
| 10x price error on one product | 10 / 10 | 10 / 10 | 7 / 10 |
| Customer IDs dropped | 10 / 10 | 10 / 10 | 1 / 10 |
| Payment label renamed | 10 / 10 | 10 / 10 | 2 / 10 |

**The 3 failures:** two discount misconfigurations in January were missed (post-holiday sales were already falling, which hid a 30% price cut, and the baseline caught both), and one regional drop was detected but blamed on the wrong segment.

**How to read this:** settings were tuned on one separate development seed (11) and then frozen. The numbers above are from five other seeds (21 to 25) that were never used for tuning.

### 2. Memo accuracy (number check)

| Test | Result |
|---|---|
| LLM memos that passed the number check on the first try (final design, 2 fresh seeds) | **20 / 20** |
| Memos shown to the user that pass the number check | **20 / 20** (guaranteed by the gate below) |
| Before computing order changes in code instead of letting the LLM subtract (seed 32) | 6 / 10 on the first try, 2 to 4 of 10 replaced by the rule-based memo |
| Deliberately corrupted memos caught by the checker | **20 / 20** |

What the check does: it pulls every number out of the memo, and each one must exist in the findings (percent and "17.5K" forms allowed, 0.5% rounding tolerance). Every driver must be named. If a memo fails, the tool asks once more, and if it fails again it shows a rule-based memo built only from the findings.

### 3. Real data check (pharmacy, nothing planted)

Real sales from an Indonesian pharmacy: 627,389 lines, 349,196 invoices, 1,004 days analysed (2023-03-27 to 2025-12-31).

| Run | Days with an alarm |
|---|---|
| Tool unchanged | 579 of 1,004 (57.7%), almost all from the price check |
| After defining a product as drug code plus unit | **55 of 1,004 (5.5%)** |

The first run failed because the price check was calibrated on retail data, where every product has one price. In the pharmacy, one drug code is sold in several pack sizes with very different prices. Changing the product definition fixed it. **No detection threshold was changed**, and the choice was made using 2023 data only.

The 55 alarms are: 10 on total revenue, 40 on a single segment (21 of them on card payments) and 5 on new values appearing for the first time. A further 9 days were recognised as public holidays and labelled "known event". **These are unexplained alarms, not a measured false-alarm rate**, because real data has no answer key. Card payments grew from almost nothing to about 9% of revenue during the period, so the segment scan overreacts to them.

## How it works

```
daily metric -> detect change -> data checks -> segment scan -> findings (JSON) -> memo -> number check -> shown
```

1. **Detect.** Baseline = median of the same weekday over the previous 4 weeks. Normal variation is measured with the median absolute deviation over 56 days, after removing the recent 7-day drift (a seasonal ramp keeps moving, an outage does not). Known events are skipped. Alert when the change is at least 3 normal moves and at least 5%.
2. **Data checks first.** Six checks: duplicates, missing stores, price outliers, empty values, row consistency (signs and arithmetic), new values. A failed check labels the day a *data issue* before anyone blames the business.
3. **Segment scan.** If the total looks normal, each region, category, payment method and device is compared with its own baseline. Small segments need a bigger drop, because they are noisier.
4. **Decompose.** Which segments explain the change, and how much comes from fewer orders vs smaller revenue per order (the two parts add up exactly to the total).
5. **Findings JSON.** Every number in one place. Even simple differences, like the change in orders, are computed here in code.
6. **Memo.** The LLM sees only the aggregated findings (never raw transactions) and must not calculate anything. A rule-based memo exists as a fallback.
7. **Number check.** See above.

Metric definitions live in one place (`src/metrics.py`) as SQL, and are unit-tested.

## Data

Neither dataset is stored in this repo. Both are licensed **CC BY 4.0**.

- **Retail (synthetic):** Shubho, O. Q. (2026). *A Synthetic Multi-Store Retail Point-of-Sale Transaction Dataset in Square POS Export Format.* Mendeley Data, V1. doi:10.17632/39xdjxgnmf.1. 970,838 line items, 30 stores, 2024 to 2025. The author states the data is fully synthetic and was generated with AI assistance.
- **Pharmacy (real):** Nugroho, D. P., Sudargo, E. R., Liong, E. C. E., Sutoyo, R. (2026). *IRPD: Indonesian Retail Pharmacy Sales and Stock Transaction Dataset (2023-2025).* Mendeley Data, V3. doi:10.17632/w6zjtdjk9m.3.

## Run it

```bash
git clone https://github.com/amit-0333/metric-investigation-copilot
cd metric-investigation-copilot
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

1. Download the retail dataset and put its files in `data/raw/` (keep the original file names, for example `01_square_item_sales_detail_24mo.csv.gz`).
2. Download the pharmacy dataset and put `sales_processed.csv` in `data/raw/irpd/`.

```bash
python -m scripts.build_retail_db
python -m scripts.build_pharmacy_db
pytest
streamlit run app/streamlit_app.py
```

The memo needs an LLM key (the app also works without it, using the rule-based memo). Copy `.env.example` to `.env`, set `LLM_API_KEY`, and set `llm.model` in `config.yaml`. The call in `src/memo.py` uses Groq's OpenAI-style API; to use another provider, change `call_llm`.

Reproduce the results (about 30 to 50 minutes for the first command, 8 GB RAM is enough):

```bash
python -m eval.retail.run_incident_eval 21 22 23 24 25
python -m eval.retail.run_gate_eval 33
python -m eval.pharmacy.run_pharmacy_eval
```

## Project structure

```
app/              Streamlit app
src/              the tool: metrics, detect, quality_checks, decompose, findings, memo, faithfulness
eval/             incident injector, scoring, evaluation runners (retail/, pharmacy/), results/
scripts/          database builders, calibration, explore/ and investigations/ (debugging evidence)
tests/            55 unit tests
docs/screenshots/ images used above
config.yaml       thresholds and the known-events calendars
```

## Limitations

- **The retail test is synthetic and self-made.** It shows the tool finds the 10 incident types I wrote, not every real incident. Incidents were never placed on holidays, so I did not test whether a real incident on Black Friday would be hidden by the known-events list.
- **The retail calendar comes from the dataset's own event calendar** (names and dates), and was extended after I saw false alarms on clean data. A real company's calendar is usually less complete. The hidden incident log was never used.
- **The pharmacy has no answer key.** The 55 alarms are unexplained, and some may be real.
- **Best at catching the start of an incident.** Long outages get absorbed into the recent-drift estimate after a few days. Detection delay was only measured on 1 to 3 day incidents.
- **The number check verifies numbers and named segments, not reasoning.** A memo can still call a drop an "outage" with no evidence for that word. The LLM is not deterministic, and 20 memos is a small sample.
- **Only additive metrics** (revenue, orders, units) are drilled down. Ratio metrics exist but are not decomposed.
- **Small, fast-growing segments are noisy** (see card payments above). A minimum-volume rule is the next improvement.
- **Pharmacy mapping:** revenue is `TotalPrice` in IDR, shift stands in for device, and there are no refunds or customer IDs, so some checks do nothing there.

## Tech

Python 3.13, DuckDB, pandas, Streamlit, PyYAML, requests, pytest. LLM through the Groq API.

The full story of what went wrong and how I fixed it is in [CASE_STUDY.md](CASE_STUDY.md).
Design details are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and the step-by-step flows are in [docs/WORKFLOW.md](docs/WORKFLOW.md).