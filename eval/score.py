import time
import pandas as pd

from src.findings import build_findings

## the two answers that mean "the tool raised an alarm"
ALARM_CLASSES = ["business_change", "data_issue"]


def check_cause(incident, findings):
    ## did the tool name the true cause?
    if incident["kind"] == "data":
        names = [c["check"] for c in findings["failed_checks"]]
        return incident["expected_check"] in names

    if incident["expected_main_driver"] is not None:
        split = findings["orders_vs_revenue_per_order"]
        if split is None:
            return False
        return split["main_driver"] == incident["expected_main_driver"]

    return incident["expected_driver"] in findings["drivers"]


def investigate_incident(con, incident, settings, events):
    ## run the tool on each incident day until it raises an alarm
    result = {
        "incident_id": incident["incident_id"],
        "type": incident["type"],
        "kind": incident["kind"],
        "start": incident["days"][0],
        "alarm": False,
        "delay_days": None,
        "classification": None,
        "kind_correct": False,
        "cause_correct": False,
        "root_cause_found": False,
        "confidence": None,
        "seconds": None,
        "drivers": "",
        "failed_checks": "",
    }

    for i in range(len(incident["days"])):
        day = incident["days"][i]
        started = time.time()
        findings = build_findings(con, "revenue", day, settings, events)
        seconds = time.time() - started

        result["classification"] = findings["classification"]
        result["seconds"] = round(seconds, 2)

        if findings["classification"] in ALARM_CLASSES:
            expected_class = "business_change"
            if incident["kind"] == "data":
                expected_class = "data_issue"

            result["alarm"] = True
            result["delay_days"] = i
            result["kind_correct"] = findings["classification"] == expected_class
            result["cause_correct"] = check_cause(incident, findings)
            result["root_cause_found"] = result["kind_correct"] and result["cause_correct"]
            result["confidence"] = findings["confidence"]
            result["drivers"] = "; ".join(findings["drivers"])
            result["failed_checks"] = "; ".join([c["check"] for c in findings["failed_checks"]])
            break

    return result


def naive_flags(daily):
    ## the simple baseline: today vs the mean and std of the last 28 days, no calendar, no weekday
    data = daily[["sale_date", "value"]].copy()
    data["sale_date"] = pd.to_datetime(data["sale_date"])
    data = data.set_index("sale_date")

    past = data["value"].shift(1)
    mean = past.rolling(28, min_periods=14).mean()
    std = past.rolling(28, min_periods=14).std()
    z_score = (data["value"] - mean) / std
    flagged = z_score.abs() >= 3
    return flagged


def naive_for_incident(naive, incident):
    ## did the simple baseline raise an alarm on any incident day?
    for i in range(len(incident["days"])):
        day = pd.to_datetime(incident["days"][i])
        if day in naive.index and bool(naive.loc[day]):
            return {"naive_alarm": True, "naive_delay_days": i}
    return {"naive_alarm": False, "naive_delay_days": None}


def pick_clean_days(rng, daily, log, n_days=100):
    ## random days with no incident (the 7 days after an incident are skipped too)
    blocked = set()
    for incident in log:
        for d in incident["days"]:
            start = pd.to_datetime(d)
            for extra in range(0, 8):
                blocked.add(start + pd.Timedelta(days=extra))

    candidates = []
    for d in daily["sale_date"]:
        day = pd.to_datetime(d)
        if day >= pd.to_datetime("2024-03-11") and day not in blocked:
            candidates.append(day.strftime("%Y-%m-%d"))
    return rng.sample(candidates, n_days)


def check_clean_day(con, day, naive, settings, events, seed):
    ## on a clean day, any alarm is a false alarm
    findings = build_findings(con, "revenue", day, settings, events)
    naive_alarm = False
    day_stamp = pd.to_datetime(day)
    if day_stamp in naive.index:
        naive_alarm = bool(naive.loc[day_stamp])
    return {
        "seed": seed,
        "date": day,
        "classification": findings["classification"],
        "known_event": findings["known_event"],
        "ours_alarm": findings["classification"] in ALARM_CLASSES,
        "naive_alarm": naive_alarm,
    }

def fair_flags(daily):
    ## fairer simple baseline: compare with the median of the same weekday in the last 4 weeks, flag 15 percent or more
    data = daily[["sale_date", "value"]].copy()
    data["sale_date"] = pd.to_datetime(data["sale_date"])
    data = data.set_index("sale_date")
    all_days = pd.date_range(data.index.min(), data.index.max())
    data = data.reindex(all_days)

    same_weekday = pd.DataFrame(index=data.index)
    for w in range(1, 5):
        same_weekday["week" + str(w)] = data["value"].shift(7 * w)
    baseline = same_weekday.median(axis=1)
    change = data["value"] / baseline - 1
    return change.abs() >= 0.15