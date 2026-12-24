import pandas as pd
from src.metrics import get_connection, get_metric
from src.detect import detect_changes, load_settings
pd.options.display.float_format = "{:.2f}".format

settings = load_settings()
con = get_connection()

## daily total revenue
daily = get_metric(con, "revenue")
result = detect_changes(
    daily,
    weeks_back=settings["weeks_back"],
    z_threshold=settings["z_threshold"],
    min_pct_change=settings["min_pct_change"],
    history_days=settings["history_days"],
)

## add the event name from the calendar (only to help us read the results)
calendar = pd.read_csv("data/raw/02_ground_truth_event_calendar.csv")
calendar["Date"] = pd.to_datetime(calendar["Date"])
result = result.merge(calendar[["Date", "Event"]], left_on="sale_date", right_on="Date", how="left")

columns = ["sale_date", "value", "baseline", "pct_change", "z_score", "direction", "Event"]

## 1. how many days were flagged
checked = result["pct_change"].notna().sum()
flagged = result[result["flagged"]]
print("1. DAYS CHECKED:", checked, "| DAYS FLAGGED:", len(flagged))
print("   flagged up:", (flagged["direction"] == "up").sum(), "| flagged down:", (flagged["direction"] == "down").sum())

## 2. the flagged days
print("2. FLAGGED DAYS")
print(flagged[columns].round(2).to_string())

## 3. flagged days grouped by event name
print("3. FLAGGED DAYS BY EVENT")
print(flagged["Event"].value_counts())

## 4. a few specific dates
print("4. SPECIFIC DATES")
dates_to_check = ["2024-11-29", "2025-11-28", "2024-12-21", "2025-12-20", "2024-12-26", "2025-03-12"]
for d in dates_to_check:
    row = result[result["sale_date"] == d]
    print(row[columns].round(2).to_string(header=False))