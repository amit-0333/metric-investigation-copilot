import random
import duckdb
import pandas as pd

from eval.inject_incidents import INCIDENT_TYPES, pick_windows, apply_incident
from eval.score import check_cause, naive_flags


def test_naive_flags_big_spike():
    dates = pd.date_range("2024-01-01", periods=40)
    values = [100 + (i % 3) for i in range(40)]
    values[39] = 300
    daily = pd.DataFrame({"sale_date": dates, "value": values})
    flags = naive_flags(daily)
    assert bool(flags.iloc[39])
    assert not bool(flags.iloc[30])


def test_check_cause_for_data_incident():
    incident = {"kind": "data", "expected_check": "duplicates", "expected_driver": None, "expected_main_driver": None}
    findings = {"failed_checks": [{"check": "duplicates", "detail": "x"}], "drivers": [], "orders_vs_revenue_per_order": None}
    assert check_cause(incident, findings)
    findings["failed_checks"] = []
    assert not check_cause(incident, findings)


def test_check_cause_for_business_driver():
    incident = {"kind": "business", "expected_check": None, "expected_driver": "region = West", "expected_main_driver": None}
    findings = {"failed_checks": [], "drivers": ["region = West"], "orders_vs_revenue_per_order": None}
    assert check_cause(incident, findings)
    findings["drivers"] = ["region = South"]
    assert not check_cause(incident, findings)


def test_check_cause_for_orders_vs_revenue_per_order():
    incident = {"kind": "business", "expected_check": None, "expected_driver": None, "expected_main_driver": "revenue_per_order"}
    findings = {"failed_checks": [], "drivers": [], "orders_vs_revenue_per_order": {"main_driver": "revenue_per_order"}}
    assert check_cause(incident, findings)


def test_pick_windows_respects_gap_and_blocked_days():
    rng = random.Random(1)
    types_list = ["device_outage"] * 5 + ["duplicate_feed"] * 5
    blocked = set(pd.date_range("2024-06-01", "2024-06-10"))
    windows = pick_windows(rng, types_list, blocked)
    assert len(windows) == 10
    for w in windows:
        for d in w["days"]:
            assert d not in blocked
    for i in range(len(windows)):
        for j in range(len(windows)):
            if i != j:
                a = windows[i]["days"]
                b = windows[j]["days"]
                far_after = (a[0] - b[-1]).days >= 21
                far_before = (b[0] - a[-1]).days >= 21
                assert far_after or far_before


def make_small_table():
    con = duckdb.connect()
    con.execute("CREATE TABLE sales (sale_date DATE, device_name VARCHAR, transaction_id VARCHAR, customer_id VARCHAR)")
    for i in range(50):
        device = "iPad POS"
        if i % 2 == 0:
            device = "Register 1"
        con.execute("INSERT INTO sales VALUES ('2024-05-01', ?, ?, 'C1')", [device, "T" + str(i)])
    return con


def test_device_outage_removes_ipad_rows():
    con = make_small_table()
    details = apply_incident(con, "device_outage", ["2024-05-01"], random.Random(1))
    left = con.execute("SELECT COUNT(*) FROM sales WHERE device_name = 'iPad POS'").fetchone()[0]
    assert left == 0
    assert details["expected_driver"] == "device_name = iPad POS"


def test_duplicate_feed_adds_rows():
    con = make_small_table()
    apply_incident(con, "duplicate_feed", ["2024-05-01"], random.Random(1))
    total = con.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
    assert total > 50


def test_customer_id_dropped_sets_nulls():
    con = make_small_table()
    apply_incident(con, "customer_id_dropped", ["2024-05-01"], random.Random(1))
    filled = con.execute("SELECT COUNT(*) FROM sales WHERE customer_id IS NOT NULL").fetchone()[0]
    assert filled == 0