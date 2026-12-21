import duckdb
import pytest
from src.decompose import decompose_by_segment, split_orders_vs_aov, scan_segments


TARGET = "2024-02-05"
BASELINE_DAYS = ["2024-01-08", "2024-01-15", "2024-01-22", "2024-01-29"]


def make_db():
    ## 4 normal Mondays, then a target Monday where Store A sells nothing
    con = duckdb.connect()
    con.execute("""
        CREATE TABLE sales (
            sale_date DATE, store_id VARCHAR, region VARCHAR, category VARCHAR,
            payment_method VARCHAR, device_name VARCHAR, qty INTEGER, net_sales DOUBLE,
            transaction_id VARCHAR, event_type VARCHAR
        )
    """)
    counter = 0
    for day in BASELINE_DAYS + [TARGET]:
        for store in ["Store A", "Store B"]:
            if day == TARGET and store == "Store A":
                continue
            for i in range(2):
                counter = counter + 1
                con.execute(
                    "INSERT INTO sales VALUES (?, ?, 'South', 'Apparel', 'Card', 'Register 1', 1, 100.0, ?, 'Payment')",
                    [day, store, "T" + str(counter)],
                )
    return con


def test_driver_store_is_found():
    con = make_db()
    result = decompose_by_segment(con, "revenue", "store_id", TARGET)
    top = result.iloc[0]
    assert top["segment"] == "Store A"
    assert top["change"] == pytest.approx(-200.0)
    assert top["change_share"] == pytest.approx(1.0)
    assert bool(top["is_driver"])


def test_unchanged_store_is_not_a_driver():
    con = make_db()
    result = decompose_by_segment(con, "revenue", "store_id", TARGET)
    store_b = result[result["segment"] == "Store B"].iloc[0]
    assert store_b["change"] == pytest.approx(0.0)
    assert not bool(store_b["is_driver"])


def test_orders_vs_revenue_per_order_split():
    con = make_db()
    split = split_orders_vs_aov(con, TARGET)
    assert split["revenue_change"] == pytest.approx(-200.0)
    assert split["orders_effect"] == pytest.approx(-200.0)
    assert split["revenue_per_order_effect"] == pytest.approx(0.0)
    assert split["main_driver"] == "orders"


def test_ratio_metric_raises_error():
    con = make_db()
    with pytest.raises(ValueError):
        decompose_by_segment(con, "refund_rate", "store_id", TARGET)


def test_bad_group_column_raises_error():
    con = make_db()
    with pytest.raises(ValueError):
        decompose_by_segment(con, "revenue", "customer_id", TARGET)

def test_scan_finds_collapsed_segment():
    con = make_db()
    alerts = scan_segments(con, "revenue", TARGET, 4, ["store_id"], 0.03, 0.30)
    assert len(alerts) == 1
    assert alerts[0]["segment"] == "Store A"


def test_scan_ignores_normal_day():
    con = make_db()
    alerts = scan_segments(con, "revenue", "2024-01-29", 4, ["store_id"], 0.03, 0.30)
    assert alerts == []