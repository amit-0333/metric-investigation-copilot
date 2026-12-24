# Workflow

## 1. Investigating a day (what happens when you click "Investigate")

```mermaid
sequenceDiagram
    participant U as User
    participant A as Streamlit app
    participant F as findings.py
    participant D as DuckDB
    participant M as memo.py
    U->>A: metric, day, scenario
    A->>D: open data (planted incident goes in an in-memory copy)
    A->>F: build_findings
    F->>D: daily metric, data checks, segment queries
    F-->>A: findings JSON
    A->>M: generate_checked_memo
    M-->>A: memo + source (LLM or rule-based)
    A-->>U: verdict, numbers, chart, drivers, memo, number check, answer key
```

Order of work inside `build_findings`:

1. Detect a change in the daily metric (baseline, drift, z-score, known events).
2. Run the six data checks. A failure means **data issue**, and the business is not blamed.
3. Classify the day.
4. If the total looks normal, scan every segment for a hidden collapse.
5. If anything happened, find the drivers and split orders vs revenue per order.
6. Set the confidence and return the findings.

## 2. Evaluating on planted incidents

```mermaid
flowchart TD
    A["real database"] --> B["copy into memory"]
    B --> C["pick dates: not on events, 21 days apart"]
    C --> D["plant 20 incidents (10 types x 2)"]
    D --> E["hidden log: true cause per incident"]
    D --> F["tool investigates each incident day"]
    F --> G["score.py compares with the log"]
    E --> G
    D --> H["tool and baseline on 100 clean days"]
    H --> G
    G --> I["detected, root cause, false alarms, delay"]
```

Rules that keep the numbers honest:

- Settings are tuned only on the **development seed (11)**, then frozen.
- Reported numbers come from **fresh seeds** (21 to 25 for detection; 33, 34 for the memo gate).
- If anything is changed after looking at a seed, that seed is retired and the result is re-measured on a new one.
- The hidden log is read only by the scoring code.
- A baseline is always run on the same days, so every number has something to be compared with.

## 3. Validating on real data (no answer key)

1. Map the new dataset to the shared table layout and build its database.
2. Write the holiday list **before** the first run.
3. Run the tool unchanged and keep the result (pharmacy run 1: 579 of 1,004 days with an alarm).
4. Diagnose the biggest source of alarms before touching anything (a single check caused 549).
5. Calibrate on one period only (2023), compare the options, and test on the other years.
6. Re-run, and report **both** runs. Remaining alarms are called unexplained, not false.

## 4. Memo generation gate

1. The LLM writes the memo from the findings.
2. The number check runs. If it fails, the model gets one more attempt.
3. A second failure, an API error or a cut-off answer shows the rule-based memo.
4. The user always gets a memo that passes the number check.

## 5. How the project was built

Each phase was built, checked on real output, and committed before the next one started.

| Phase | Built | Check before moving on |
|---|---|---|
| 0 | data inspection | row counts and dates match the dataset's report |
| 1 | DuckDB load and metrics layer | totals match the report; 10 tests |
| 2 | baseline and change detection | clean-data flags inspected day by day |
| 3 | six data checks, known-events list | false alarms on clean data 16 to 0 |
| 4 | drill-down and findings JSON | a deleted iPad POS day is found, with the right driver |
| 5 | incident injector, hidden log, scoring | fresh-seed run: 98 of 100 detected |
| 6 | LLM memo and number check | corrupted memos caught 20 of 20 |
| 7 | Streamlit app and the memo gate | 20 of 20 shown memos pass on fresh seeds |
| 8 | pharmacy validation | alarm days 57.7% to 5.5% |
| 9 | docs and structure | README, case study, this file |

Habits that mattered:

- Print the output and read it before changing code.
- Diagnose first, then change one thing, then measure again.
- Keep failed runs in the report.
- Commit after each verified phase.

## 6. Commands

| Task | Command |
|---|---|
| Activate the environment | `.venv\Scripts\activate` |
| Build the retail database | `python -m scripts.build_retail_db` |
| Build the pharmacy database | `python -m scripts.build_pharmacy_db` |
| Run all tests | `pytest` |
| Start the app | `streamlit run app/streamlit_app.py` |
| Retail incident evaluation | `python -m eval.retail.run_incident_eval 21 22 23 24 25` |
| Memo gate evaluation | `python -m eval.retail.run_gate_eval 33` |
| Pharmacy evaluation | `python -m eval.pharmacy.run_pharmacy_eval` |
| Summarise the pharmacy run | `python -m eval.pharmacy.summarize_pharmacy` |

## 7. Adding a new dataset: checklist

1. Download it and note its licence and citation.
2. Inspect it first: rows, columns, nulls, duplicates, date range, closed days.
3. Write a build script that maps it to the `sales` layout.
4. Write its known-events list before running anything.
5. Run the tool unchanged and keep the numbers.
6. Calibrate on an early period, test on a later one.
7. Write down what the data cannot tell you (missing columns, no answer key).