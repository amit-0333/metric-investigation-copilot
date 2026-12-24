import random
import pandas as pd

from src.detect import load_settings
from src.metrics import get_metric
from src.decompose import scan_segments
from eval.inject_incidents import build_world
from eval.score import pick_clean_days

settings = load_settings()
dims = ["region", "category", "payment_method", "device_name"]

## rebuild the same world as run_eval (same seed gives the same incidents and clean days)
con, log = build_world(11, per_type=2)
daily = get_metric(con, "revenue")


def worst_gap(day):
    ## the biggest drop of any segment compared with the total (drop gap 0 returns all segments that fell more than the total)
    alerts = scan_segments(con, "revenue", day, settings["weeks_back"], dims, settings["segment_min_share"], 0.0)
    if len(alerts) == 0:
        return 0.0, ""
    worst = min(alerts, key=lambda a: a["gap"])
    return worst["gap"], worst["dimension"] + " = " + worst["segment"]


## part 1: first day of every incident that has a segment as its cause
print("1. INCIDENTS (first day): worst segment gap")
rows = []
for incident in log:
    if incident["expected_driver"] is None:
        continue
    gap, name = worst_gap(incident["days"][0])
    rows.append([incident["incident_id"], incident["type"], round(gap, 3), name, incident["expected_driver"]])
table = pd.DataFrame(rows, columns=["incident", "type", "worst_gap", "worst_segment", "expected"])
print(table.sort_values("worst_gap").to_string())

## part 2: the 100 clean days (same days as run_eval)
print("2. CLEAN DAYS: 20 worst gaps")
clean_days = pick_clean_days(random.Random(1011), daily, log, n_days=100)
rows = []
for day in clean_days:
    gap, name = worst_gap(day)
    rows.append([day, round(gap, 3), name])
clean = pd.DataFrame(rows, columns=["date", "worst_gap", "worst_segment"])
print(clean.sort_values("worst_gap").head(20).to_string())