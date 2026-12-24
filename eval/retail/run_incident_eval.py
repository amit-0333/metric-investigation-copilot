import sys
import json
import random
import pandas as pd

from src.detect import load_settings, load_known_events
from src.metrics import get_metric
from eval.inject_incidents import build_world
from eval.score import investigate_incident, fair_flags, naive_for_incident, pick_clean_days, check_clean_day

def pct(a, b):
    if b == 0:
        return 0
    return round(100 * a / b, 1)


def main():
    ## seeds can be given on the command line, for example: python -m eval.run_eval 11 12
    seeds = [11]
    if len(sys.argv) > 1:
        seeds = [int(x) for x in sys.argv[1:]]

    settings = load_settings()
    events = load_known_events()
    all_incidents = []
    all_clean = []

    for seed in seeds:
        print("BUILDING WORLD, seed", seed)
        con, log = build_world(seed, per_type=2)
        daily = get_metric(con, "revenue")
        naive = fair_flags(daily)

        print("INVESTIGATING", len(log), "INCIDENTS")
        for incident in log:
            result = investigate_incident(con, incident, settings, events)
            result.update(naive_for_incident(naive, incident))
            all_incidents.append(result)
            print("  ", result["incident_id"], result["type"], "| alarm:", result["alarm"], "| root cause found:", result["root_cause_found"])

        print("CHECKING 100 CLEAN DAYS")
        rng = random.Random(seed + 1000)
        clean_days = pick_clean_days(rng, daily, log, n_days=100)
        for day in clean_days:
            all_clean.append(check_clean_day(con, day, naive, settings, events, seed))
        con.close()

    inc = pd.DataFrame(all_incidents)
    clean = pd.DataFrame(all_clean)
    inc.to_csv("eval/results/incident_results.csv", index=False)
    clean.to_csv("eval/results/clean_day_results.csv", index=False)

    n = len(inc)
    detected = int(inc["alarm"].sum())
    naive_detected = int(inc["naive_alarm"].sum())
    root_found = int(inc["root_cause_found"].sum())
    kind_correct = int(inc["kind_correct"].sum())
    ours_false = int(clean["ours_alarm"].sum())
    naive_false = int(clean["naive_alarm"].sum())
    n_clean = len(clean)
    median_delay = inc["delay_days"].dropna().median()
    avg_seconds = inc["seconds"].dropna().mean()

    print("")
    print("HEADLINE NUMBERS")
    print("incidents planted:", n)
    print("detected, ours:", detected, "of", n, "(" + str(pct(detected, n)) + "%)")
    print("detected, naive baseline:", naive_detected, "of", n, "(" + str(pct(naive_detected, n)) + "%)")
    print("root cause found, ours:", root_found, "of", n, "(" + str(pct(root_found, n)) + "%)")
    print("data vs business correct, among detected:", kind_correct, "of", detected, "(" + str(pct(kind_correct, detected)) + "%)")
    print("median detection delay (days):", median_delay)
    print("false alarms on clean days, ours:", ours_false, "of", n_clean, "(" + str(pct(ours_false, n_clean)) + "%)")
    print("false alarms on clean days, naive:", naive_false, "of", n_clean, "(" + str(pct(naive_false, n_clean)) + "%)")
    print("average seconds per investigation:", round(avg_seconds, 2))

    print("")
    print("BY INCIDENT TYPE")
    by_type = inc.groupby("type").agg(
        n=("incident_id", "count"),
        detected=("alarm", "sum"),
        root_cause_found=("root_cause_found", "sum"),
        naive_detected=("naive_alarm", "sum"),
    )
    print(by_type)

    print("")
    print("MISSED OR WRONG INCIDENTS")
    problems = inc[inc["root_cause_found"] == False]
    print(problems[["incident_id", "type", "start", "alarm", "classification", "drivers", "failed_checks"]].to_string())

    print("")
    print("FALSE ALARMS (OURS)")
    print(clean[clean["ours_alarm"]][["date", "classification"]].to_string())

    summary = {
        "seeds": seeds,
        "incidents": n,
        "detected": detected,
        "naive_detected": naive_detected,
        "root_cause_found": root_found,
        "kind_correct": kind_correct,
        "clean_days": n_clean,
        "ours_false_alarms": ours_false,
        "naive_false_alarms": naive_false,
        "median_delay_days": float(median_delay),
        "avg_seconds": round(float(avg_seconds), 2),
    }
    file = open("eval/results/eval_summary.json", "w")
    json.dump(summary, file, indent=2)
    file.close()


main()