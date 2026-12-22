import json
import pandas as pd
from src.metrics import get_metric
from src.detect import detect_changes, apply_known_events, get_event_days
from src.quality_checks import run_all_checks
from src.decompose import ADDITIVE_METRICS, decompose_by_segment, split_orders_vs_aov, scan_segments

DIMENSIONS = ["region", "store_id", "category", "payment_method", "device_name"]
SCAN_DIMENSIONS = ["region", "category", "payment_method", "device_name"]


def to_number(value):
    ## turn numpy numbers into normal numbers, and empty values into None
    if pd.isna(value):
        return None
    return round(float(value), 3)


def build_findings(con, metric, target_day, settings, known_events):
    if metric not in ADDITIVE_METRICS:
        raise ValueError("findings only work for: " + ", ".join(ADDITIVE_METRICS))
    target_day = str(target_day)

    ## step 1: detect, using the same settings as before
    daily = get_metric(con, metric)
    result = detect_changes(
        daily,
        weeks_back=settings["weeks_back"],
        z_threshold=settings["z_threshold"],
        min_pct_change=settings["min_pct_change"],
        history_days=settings["history_days"],
        ignore_days=get_event_days(known_events),
    )
    result = apply_known_events(result, known_events)
    rows = result[result["sale_date"] == pd.to_datetime(target_day)]
    if len(rows) == 0:
        raise ValueError("no data for day: " + target_day)
    row = rows.iloc[0]

    has_event = not pd.isna(row["known_event"])
    flagged = bool(row["flagged"])
    flagged_raw = bool(row["flagged_raw"])

    ## step 2: data quality checks (closed stores on a known event are normal)
    failed_checks = []
    for check in run_all_checks(con, target_day):
        if check["status"] == "fail":
            if check["check"] == "missing_stores" and has_event:
                continue
            failed_checks.append({"check": check["check"], "detail": check["detail"]})

    ## step 3: classify the day
    if len(failed_checks) > 0:
        classification = "data_issue"
    elif flagged_raw and has_event:
        classification = "known_event"
    elif flagged:
        classification = "business_change"
    else:
        classification = "no_change"

    ## step 3b: total looks normal, so scan the segments for a hidden drop
    segment_alerts = []
    if classification == "no_change" and not has_event:
        segment_alerts = scan_segments(
            con, metric, target_day, settings["weeks_back"], SCAN_DIMENSIONS,
            settings["segment_min_share"], settings["segment_drop_gap"],
            settings["segment_small_share"], settings["segment_small_gap"],
        )
        if len(segment_alerts) > 0:
            classification = "business_change"

    ## step 4: find the segments behind the change (only when something happened)
    segments = {}
    drivers = []
    orders_split = None
    if classification != "no_change":
        for dimension in DIMENSIONS:
            table = decompose_by_segment(con, metric, dimension, target_day, settings["weeks_back"], top_n=3)
            rows_list = []
            for i in range(len(table)):
                r = table.iloc[i]
                rows_list.append({
                    "segment": str(r["segment"]),
                    "value": to_number(r["value"]),
                    "baseline": to_number(r["baseline"]),
                    "change": to_number(r["change"]),
                    "change_share": to_number(r["change_share"]),
                    "is_driver": bool(r["is_driver"]),
                })
                if bool(r["is_driver"]):
                    drivers.append(dimension + " = " + str(r["segment"]))
            segments[dimension] = rows_list
        if metric == "revenue":
            orders_split = split_orders_vs_aov(con, target_day, settings["weeks_back"])

    ## when the alarm came from the segment scan, the alerts are the drivers
    if len(segment_alerts) > 0:
        drivers = []
        for alert in segment_alerts:
            drivers.append(alert["dimension"] + " = " + alert["segment"])

    ## step 5: confidence
    z_score = to_number(row["z_score"])
    if classification == "no_change" or classification == "known_event":
        confidence = "not_applicable"
    elif len(drivers) == 0:
        confidence = "low"
    elif z_score is not None and abs(z_score) >= 5:
        confidence = "high"
    else:
        confidence = "medium"

    known_event = None
    ## numbers that the memo needs, calculated here in code so the LLM never has to calculate
    derived = None
    if orders_split is not None:
        orders_change = orders_split["orders_today"] - orders_split["orders_baseline"]
        orders_change_pct = None
        if orders_split["orders_baseline"] > 0:
            orders_change_pct = orders_change / orders_split["orders_baseline"]
        derived = {
            "orders_change": round(orders_change, 2),
            "orders_change_pct": to_number(orders_change_pct),
        }
    if has_event:
        known_event = str(row["known_event"])

    return {
        "metric": metric,
        "date": target_day,
        "observed": to_number(row["value"]),
        "baseline": to_number(row["baseline"]),
        "expected_low": to_number(row["expected_low"]),
        "expected_high": to_number(row["expected_high"]),
        "pct_change": to_number(row["pct_change"]),
        "z_score": z_score,
        "direction": str(row["direction"]),
        "known_event": known_event,
        "flagged": flagged,
        "classification": classification,
        "failed_checks": failed_checks,
        "orders_vs_revenue_per_order": orders_split,
        "segment_alerts": segment_alerts,
        "segments": segments,
        "drivers": drivers,
        "confidence": confidence,
        "derived": derived,
    }


def save_findings(findings, path):
    file = open(path, "w")
    json.dump(findings, file, indent=2)
    file.close()