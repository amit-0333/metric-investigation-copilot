import duckdb
import pytest
from src.metrics import get_metric


def make_test_db():
    ## a tiny table with hand-made rows so we know the right answers
    con = duckdb.connect()
    con.execute("""
        CREATE TABLE sales (
            sale_date DATE, store_id VARCHAR, city VARCHAR, region VARCHAR,
            category VARCHAR, item VARCHAR, payment_method VARCHAR, device_name VARCHAR,
            qty INTEGER, net_sales DOUBLE, transaction_id VARCHAR, event_type VARCHAR
        )
    """)
    con.execute("""
        INSERT INTO sales VALUES
        ('2024-01-01','Store 01','Austin','South','Apparel','Jacket','Card','Register 1',1,10.0,'T1','Payment'),
        ('2024-01-01','Store 01','Austin','South','Apparel','Shirt','Card','Register 1',2,20.0,'T1','Payment'),
        ('2024-01-01','Store 01','Austin','South','Beauty','Lipstick','Cash','iPad POS',1,30.0,'T2','Payment'),
        ('2024-01-01','Store 01','Austin','South','Apparel','Jacket','Card','Register 1',-1,-10.0,'T3','Refund'),
        ('2024-01-02','Store 02','Dallas','South','Beauty','Lipstick','Cash','iPad POS',1,5.0,'T4','Payment')
    """)
    return con


def test_revenue_is_net_of_refunds():
    con = make_test_db()
    result = get_metric(con, "revenue")
    assert result["value"].iloc[0] == pytest.approx(50.0)


def test_orders_count_distinct_payment_transactions():
    con = make_test_db()
    result = get_metric(con, "orders")
    assert result["value"].iloc[0] == 2


def test_units_ignore_refunds():
    con = make_test_db()
    result = get_metric(con, "units")
    assert result["value"].iloc[0] == 4


def test_average_order_value():
    con = make_test_db()
    result = get_metric(con, "average_order_value")
    assert result["value"].iloc[0] == pytest.approx(30.0)


def test_refund_rate():
    con = make_test_db()
    result = get_metric(con, "refund_rate")
    assert result["value"].iloc[0] == pytest.approx(0.5)


def test_items_per_order():
    con = make_test_db()
    result = get_metric(con, "items_per_order")
    assert result["value"].iloc[0] == pytest.approx(2.0)


def test_group_by_store():
    con = make_test_db()
    result = get_metric(con, "revenue", group_by="store_id")
    assert len(result) == 2


def test_date_filter():
    con = make_test_db()
    result = get_metric(con, "revenue", start_date="2024-01-02")
    assert len(result) == 1
    assert result["value"].iloc[0] == pytest.approx(5.0)


def test_unknown_metric_raises_error():
    con = make_test_db()
    with pytest.raises(ValueError):
        get_metric(con, "profit_magic")


def test_bad_group_column_raises_error():
    con = make_test_db()
    with pytest.raises(ValueError):
        get_metric(con, "revenue", group_by="customer_id")