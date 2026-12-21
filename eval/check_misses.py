import random
import pandas as pd

from src.detect import load_settings, load_known_events, detect_changes, apply_known_events, get_event_days
from src.metrics import get_metric, get_connection
from eval.inject_incidents import build_world
from eval.score import naive_flags, pick_clean_days

pd.options.display.float_format = "{:.3f}".format

settings = load_settings()
events = load_known_events()

## rebuild the same world (same seed gives the same incidents)
con, log = build_world(11, per_type=2)
daily = get_metric(con, "revenue")
real_con = get_connection()
real_daily = get_metric(real_con, "revenue")

result = detect_changes(
    daily,
    weeks_back=settings["weeks_back"],
    z_threshold=settings["z_threshold"],
    min_pct_change=settings["min_pct_change"],
    history_days=settings["history_days"],
    ignore_days=get_event_days(events),
)
result = apply_known_events(result, events)
result["date_text"] = result["sale_date"].dt.strftime("%Y-%m-%d")
real_daily["date_text"] = pd.to_datetime(real_daily["sale_date"]).dt.strftime("%Y-%m-%d")
real_values = dict(zip(real_daily["date_text"], real_daily["value"]))

## part 1: the missed incidents, day by day
results_table = pd.read_csv("eval/results/incident_results.csv")
missed_ids = list(results_table[results_table["root_cause_found"] == False]["incident_id"])

print("1. MISSED INCIDENTS, DAY BY DAY")
for incident in log:
    if incident["incident_id"] not in missed_ids:
        continue
    print(incident["incident_id"], incident["type"], "| target:", incident["target"])
    for day in incident["days"]:
        row = result[result["date_text"] == day].iloc[0]
        real_value = real_values[day]
        removed = 1 - row["value"] / real_value
        print("   ", day,
              "| revenue removed:", round(100 * removed, 1), "%",
              "| pct_change:", round(row["pct_change"], 3),
              "| drift:", round(row["drift"], 3),
              "| adjusted:", round(row["adjusted_change"], 3),
              "| normal_std:", round(row["normal_std"], 3),
              "| z:", round(row["z_score"], 2))

## part 2: a fairer simple baseline: same weekday as 4 weeks median, flag if the change is 15 percent or more
## no calendar, no drift, no decomposition
fair_flag = result["pct_change"].abs() >= 0.15
fair_by_date = dict(zip(result["date_text"], fair_flag))
naive = naive_flags(daily)

caught = 0
for incident in log:
    hit = False
    for day in incident["days"]:
        if fair_by_date.get(day, False):
            hit = True
    if hit:
        caught = caught + 1

rng = random.Random(1011)
clean_days = pick_clean_days(rng, daily, log, n_days=100)
fair_false = 0
for day in clean_days:
    if fair_by_date.get(day, False):
        fair_false = fair_false + 1

print("2. FAIRER BASELINE (same weekday median, flag at 15 percent)")
print("incidents detected:", caught, "of", len(log))
print("false alarms on the same 100 clean days:", fair_false)
print("3. OLD NAIVE BASELINE: days flagged in the whole period:", int(naive.sum()), "of", len(naive))