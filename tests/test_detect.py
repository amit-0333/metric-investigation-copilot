import pandas as pd
from src.detect import detect_changes


def make_daily():
    ## 70 normal days with a weekly pattern, then one big drop on the last day
    dates = pd.date_range("2024-01-01", periods=71)
    values = []
    for i in range(71):
        pattern = 100 + 10 * (i % 7)
        noise = (i % 3) - 1
        values.append(pattern + noise)
    values[70] = 50.0
    return pd.DataFrame({"sale_date": dates, "value": values})


def test_normal_days_are_not_flagged():
    result = detect_changes(make_daily())
    assert result["flagged"].iloc[:70].sum() == 0


def test_big_drop_is_flagged():
    result = detect_changes(make_daily())
    assert bool(result["flagged"].iloc[70])


def test_baseline_uses_same_weekday():
    result = detect_changes(make_daily())
    assert result["baseline"].iloc[70] == 99.5


def test_first_week_has_no_baseline():
    result = detect_changes(make_daily())
    assert result["baseline"].iloc[:7].isna().all()


def test_drop_direction_is_down():
    result = detect_changes(make_daily())
    assert result["direction"].iloc[70] == "down"