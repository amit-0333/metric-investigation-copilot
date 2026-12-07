import duckdb
from datetime import date, timedelta
from src.quality_checks import run_all_checks

TODAY = "2024-01-29"


def add_row(con, day, store, item, price, qty, txn, payment="Card", event_type="Payment", customer="C1", category="Apparel", discounts=0.0):
    gross = qty * price
    net = gross + discounts
    con.execute(
        "INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [day, "10:00:00", store, category, item, qty, price, gross, discounts, net, txn, payment, "Register 1", customer, event_type],
    )


def add_normal_day(con, day, stores):
    for store in stores:
        add_row(con, day, store, "Jacket", 100.0, 1, "T-" + day + "-" + store + "-J", customer=None)
        add_row(con, day, store, "Shirt", 20.0, 2, "T-" + day + "-" + store + "-S", customer="C1")


def make_db(today_stores=("Store 01", "Store 02")):
    con = duckdb.connect()
    con.execute("""
        CREATE TABLE sales (
            sale_date DATE, sale_time TIME, store_id VARCHAR, category VARCHAR, item VARCHAR,
            qty INTEGER, unit_price DOUBLE, gross_sales DOUBLE, discounts DOUBLE, net_sales DOUBLE,
            transaction_id VARCHAR, payment_method VARCHAR, device_name VARCHAR,
            customer_id VARCHAR, event_type VARCHAR
        )
    """)
    ## 28 normal days of history
    for i in range(28):
        day = (date(2024, 1, 1) + timedelta(days=i)).strftime("%Y-%m-%d")
        add_normal_day(con, day, ("Store 01", "Store 02"))
    ## the day we check
    add_normal_day(con, TODAY, today_stores)
    return con


def find(results, name):
    for r in results:
        if r["check"] == name:
            return r


def test_clean_day_passes_all_checks():
    con = make_db()
    results = run_all_checks(con, TODAY)
    assert len(results) == 6
    for r in results:
        assert r["status"] == "pass"


def test_duplicate_row_is_caught():
    con = make_db()
    add_row(con, TODAY, "Store 01", "Jacket", 100.0, 1, "T-" + TODAY + "-Store 01-J", customer=None)
    results = run_all_checks(con, TODAY)
    assert find(results, "duplicates")["status"] == "fail"


def test_missing_store_is_caught():
    con = make_db(today_stores=("Store 01",))
    results = run_all_checks(con, TODAY)
    assert find(results, "missing_stores")["status"] == "fail"


def test_price_outlier_is_caught():
    con = make_db()
    add_row(con, TODAY, "Store 01", "Jacket", 1000.0, 1, "T-bad")
    results = run_all_checks(con, TODAY)
    assert find(results, "price_outliers")["status"] == "fail"


def test_null_value_is_caught():
    con = make_db()
    add_row(con, TODAY, "Store 01", "Jacket", 100.0, 1, "T-bad", category=None)
    results = run_all_checks(con, TODAY)
    assert find(results, "null_values")["status"] == "fail"


def test_wrong_sign_is_caught():
    con = make_db()
    add_row(con, TODAY, "Store 01", "Shirt", 20.0, -1, "T-bad", event_type="Payment")
    results = run_all_checks(con, TODAY)
    assert find(results, "row_consistency")["status"] == "fail"


def test_new_payment_method_is_caught():
    con = make_db()
    add_row(con, TODAY, "Store 01", "Jacket", 100.0, 1, "T-bad", payment="Crypto")
    results = run_all_checks(con, TODAY)
    assert find(results, "new_values")["status"] == "fail"