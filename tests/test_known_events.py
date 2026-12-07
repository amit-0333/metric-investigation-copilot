import pandas as pd
from src.detect import detect_changes, apply_known_events


def make_daily():
    ## 70 normal days with a weekly pattern, then one big drop on the last day (2024-03-11)
    dates = pd.date_range("2024-01-01", periods=71)
    values = []
    for i in range(71):
        pattern = 100 + 10 * (i % 7)
        noise = (i % 3) - 1
        values.append(pattern + noise)
    values[70] = 50.0
    return pd.DataFrame({"sale_date": dates, "value": values})


def test_known_event_day_is_not_flagged():
    result = detect_changes(make_daily())
    events = [{"name": "Big Sale", "start": "2024-03-11", "end": "2024-03-11"}]
    result = apply_known_events(result, events)
    assert bool(result["flagged_raw"].iloc[70])
    assert not bool(result["flagged"].iloc[70])
    assert result["known_event"].iloc[70] == "Big Sale"


def test_day_outside_event_stays_flagged():
    result = detect_changes(make_daily())
    events = [{"name": "Big Sale", "start": "2024-03-10", "end": "2024-03-10"}]
    result = apply_known_events(result, events)
    assert bool(result["flagged"].iloc[70])