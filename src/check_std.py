import pandas as pd
from src.metrics import get_connection, get_metric
from src.detect import detect_changes, load_settings, load_known_events, get_event_days

pd.options.display.float_format = "{:.3f}".format

settings = load_settings()
events = load_known_events()
con = get_connection()

daily = get_metric(con, "revenue")
result = detect_changes(
    daily,
    weeks_back=settings["weeks_back"],
    z_threshold=settings["z_threshold"],
    min_pct_change=settings["min_pct_change"],
    history_days=settings["history_days"],
    ignore_days=get_event_days(events),
)

## 1. normal variation on the what-if day
target = pd.to_datetime("2025-03-12")
row = result[result["sale_date"] == target].iloc[0]
print("1. NORMAL STD ON 2025-03-12:", round(row["normal_std"], 3))

## 2. the 20 biggest changes in the 56 days before it
window = result[(result["sale_date"] < target) & (result["sale_date"] >= target - pd.Timedelta(days=56))].copy()
window["abs_change"] = window["pct_change"].abs()
print("2. BIGGEST CHANGES IN THE 56 DAYS BEFORE")
print(window.sort_values("abs_change", ascending=False).head(20)[["sale_date", "value", "baseline", "pct_change"]].to_string())

## 3. how big is a typical day on non-event days (whole period)
event_days = get_event_days(events)
normal = result[~result["sale_date"].isin(event_days)]["pct_change"].dropna()
print("3. TYPICAL CHANGE ON NON-EVENT DAYS")
print("median absolute change:", round(normal.abs().median(), 3))
print("std:", round(normal.std(), 3))
print("days with abs change above 15%:", int((normal.abs() > 0.15).sum()), "of", len(normal))