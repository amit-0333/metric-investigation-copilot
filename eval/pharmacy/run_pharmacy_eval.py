import duckdb
import yaml
import pandas as pd

from src.metrics import get_metric
from src.detect import load_settings, detect_changes, apply_known_events, get_event_days
from src.findings import build_findings

DB_PATH = "data/processed/pharmacy.duckdb"
START_DAY = "2023-03-27"
END_DAY = "2025-12-31"

pd.options.display.float_format = "{:.2f}".format
pd.options.display.width = 200


def main():
    settings = load_settings()
    events = yaml.safe_load(open("config.yaml"))["known_events_idn"]

    con = duckdb.connect(DB_PATH, read_only=True)
    con.execute("SET memory_limit='4GB'")

    ## days with sales, and days without sales (the shop was closed)
    all_days = pd.date_range(START_DAY, END_DAY)
    rows = con.execute("SELECT DISTINCT sale_date FROM sales WHERE sale_date >= ? AND sale_date <= ?", [START_DAY, END_DAY]).fetchall()
    sales_days = set([pd.to_datetime(r[0]) for r in rows])
    closed_days = [d for d in all_days if d not in sales_days]

    ## part 1: revenue flags without the calendar, and with the calendar
    daily = get_metric(con, "revenue")
    no_calendar = detect_changes(
        daily,
        weeks_back=settings["weeks_back"],
        z_threshold=settings["z_threshold"],
        min_pct_change=settings["min_pct_change"],
        history_days=settings["history_days"],
    )
    with_calendar = detect_changes(
        daily,
        weeks_back=settings["weeks_back"],
        z_threshold=settings["z_threshold"],
        min_pct_change=settings["min_pct_change"],
        history_days=settings["history_days"],
        ignore_days=get_event_days(events),
    )
    with_calendar = apply_known_events(with_calendar, events)

    in_window = no_calendar["sale_date"].isin(sales_days)
    flags_no_calendar = int(no_calendar[in_window]["flagged"].sum())
    in_window2 = with_calendar["sale_date"].isin(sales_days)
    flags_with_calendar = int(with_calendar[in_window2]["flagged"].sum())

    ## part 2: the full investigation for every day with sales
    records = []
    count = 0
    for day in sorted(sales_days):
        count = count + 1
        findings = build_findings(con, "revenue", day.strftime("%Y-%m-%d"), settings, events)
        records.append({
            "date": findings["date"],
            "classification": findings["classification"],
            "known_event": findings["known_event"],
            "pct_change": findings["pct_change"],
            "z_score": findings["z_score"],
            "drivers": "; ".join(findings["drivers"]),
            "failed_checks": "; ".join([c["check"] for c in findings["failed_checks"]]),
        })
        if count % 100 == 0:
            print("done", count, "days")

    df = pd.DataFrame(records)
    df.to_csv("eval/results/pharmacy_days.csv", index=False)

    alarms = df[df["classification"].isin(["business_change", "data_issue"])]

    print("")
    print("HEADLINE NUMBERS")
    print("days analysed:", len(df))
    print("days with no sales (shop closed):", len(closed_days))
    print("   ", [d.strftime("%Y-%m-%d") for d in closed_days])
    print("revenue flags without any calendar:", flags_no_calendar)
    print("revenue flags with the holiday calendar:", flags_with_calendar)
    print("")
    print("FINAL CLASSIFICATION OF EVERY DAY")
    print(df["classification"].value_counts())
    print("alarms (business change + data issue):", len(alarms), "of", len(df), "days =", round(100 * len(alarms) / len(df), 1), "per 100 days")

    print("")
    print("DATA ISSUES BY CHECK")
    counts = {}
    for text in df["failed_checks"]:
        if text != "":
            for name in text.split("; "):
                counts[name] = counts.get(name, 0) + 1
    print(counts)

    print("")
    print("ALARM DAYS")
    print(alarms[["date", "classification", "pct_change", "z_score", "drivers", "failed_checks"]].to_string())


main()