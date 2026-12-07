import pandas as pd
from src.metrics import get_connection, get_metric
from src.detect import detect_changes, load_settings, load_known_events, apply_known_events
from src.quality_checks import run_all_checks

pd.options.display.float_format = "{:.2f}".format

settings = load_settings()
events = load_known_events()
con = get_connection()

## part 1: false alarms before and after the known events list (clean data, nothing planted)
daily = get_metric(con, "revenue")
result = detect_changes(
    daily,
    weeks_back=settings["weeks_back"],
    z_threshold=settings["z_threshold"],
    min_pct_change=settings["min_pct_change"],
    history_days=settings["history_days"],
)
result = apply_known_events(result, events)

print("1. FALSE ALARMS ON CLEAN DATA")
print("flagged before known events:", result["flagged_raw"].sum())
print("flagged after known events:", result["flagged"].sum())
print(result[result["flagged"]][["sale_date", "value", "baseline", "pct_change", "z_score"]])

## part 2: run the 6 quality checks on every day after the first 28 days
days = pd.date_range("2024-01-29", "2025-12-31")
check_names = [r["check"] for r in run_all_checks(con, "2024-02-15")]
failed_days = {}
for name in check_names:
    failed_days[name] = []

print("2. RUNNING QUALITY CHECKS ON", len(days), "DAYS (can take a few minutes)")
for day in days:
    day_text = day.strftime("%Y-%m-%d")
    for r in run_all_checks(con, day_text):
        if r["status"] == "fail":
            failed_days[r["check"]].append(day_text + " | " + r["detail"])

print("3. FAILED DAYS PER CHECK (clean data, so we want near 0)")
for name in check_names:
    print(name, ":", len(failed_days[name]))

print("4. FIRST 10 FAILED DAYS PER CHECK")
for name in check_names:
    if len(failed_days[name]) > 0:
        print(name)
        for line in failed_days[name][:10]:
            print("   ", line)