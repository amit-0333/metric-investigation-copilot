import pandas as pd

## how many days of history we compare against
HISTORY_DAYS = 28


def history_start(day):
    ## first day of the history window
    start = pd.to_datetime(day) - pd.Timedelta(days=HISTORY_DAYS)
    return start.strftime("%Y-%m-%d")


def make_result(name, failed, value, detail):
    status = "pass"
    if failed:
        status = "fail"
    return {"check": name, "status": status, "value": value, "detail": detail}


def count_rows(con, day):
    return con.execute("SELECT COUNT(*) FROM sales WHERE sale_date = ?", [day]).fetchone()[0]


def check_duplicates(con, day):
    ## same transaction, time, store, item, qty and amount appearing more than once
    total = count_rows(con, day)
    query = """
        SELECT COALESCE(SUM(num - 1), 0) FROM (
            SELECT COUNT(*) AS num FROM sales
            WHERE sale_date = ?
            GROUP BY transaction_id, sale_time, store_id, item, qty, net_sales
            HAVING COUNT(*) > 1
        )
    """
    dup_rows = int(con.execute(query, [day]).fetchone()[0])
    rate = 0
    if total > 0:
        rate = dup_rows / total
    failed = rate > 0.03
    detail = str(dup_rows) + " duplicate rows out of " + str(total)
    return make_result("duplicates", failed, rate, detail)


def check_missing_stores(con, day):
    ## stores that sold in the last 28 days but have no rows today
    start = history_start(day)
    old_rows = con.execute("SELECT DISTINCT store_id FROM sales WHERE sale_date >= ? AND sale_date < ?", [start, day]).fetchall()
    today_rows = con.execute("SELECT DISTINCT store_id FROM sales WHERE sale_date = ?", [day]).fetchall()
    old_stores = set(row[0] for row in old_rows)
    today_stores = set(row[0] for row in today_rows)
    missing = sorted(old_stores - today_stores)
    failed = len(missing) > 0
    detail = str(len(missing)) + " stores missing: " + ", ".join(missing[:5])
    return make_result("missing_stores", failed, len(missing), detail)


def check_price_outliers(con, day):
    ## unit price very different from the item's usual price in the last 28 days
    start = history_start(day)
    total = count_rows(con, day)
    query = """
        WITH typical AS (
            SELECT item, MEDIAN(unit_price) AS typical_price
            FROM sales
            WHERE sale_date >= ? AND sale_date < ? AND event_type = 'Payment'
            GROUP BY item
        )
        SELECT COUNT(*) FROM sales s
        JOIN typical t ON s.item = t.item
        WHERE s.sale_date = ?
        AND ABS(s.unit_price / t.typical_price - 1) > 0.5
    """
    bad_rows = con.execute(query, [start, day, day]).fetchone()[0]
    rate = 0
    if total > 0:
        rate = bad_rows / total
    failed = rate > 0.005
    detail = str(bad_rows) + " rows with a strange price out of " + str(total)
    return make_result("price_outliers", failed, rate, detail)


def check_null_values(con, day):
    ## empty values in important columns, and a jump in empty customer ids
    key_columns = ["category", "item", "payment_method", "store_id", "unit_price", "transaction_id"]
    conditions = []
    for col in key_columns:
        conditions.append(col + " IS NULL")
    where_nulls = " OR ".join(conditions)
    query = "SELECT COUNT(*) FROM sales WHERE sale_date = ? AND (" + where_nulls + ")"
    null_rows = con.execute(query, [day]).fetchone()[0]

    ## customer id empty rate today vs history
    start = history_start(day)
    rate_query = "SELECT AVG(CASE WHEN customer_id IS NULL THEN 1.0 ELSE 0.0 END) FROM sales WHERE "
    today_rate = con.execute(rate_query + "sale_date = ?", [day]).fetchone()[0]
    history_rate = con.execute(rate_query + "sale_date >= ? AND sale_date < ?", [start, day]).fetchone()[0]
    shift = 0
    if today_rate is not None and history_rate is not None:
        shift = abs(float(today_rate) - float(history_rate))

    failed = null_rows > 0 or shift > 0.15
    detail = str(null_rows) + " rows with empty key columns, customer id empty rate moved " + str(round(shift, 3))
    return make_result("null_values", failed, null_rows, detail)


def check_row_consistency(con, day):
    ## payments must be positive, refunds negative, and net = gross + discounts
    query = """
        SELECT COUNT(*) FROM sales
        WHERE sale_date = ? AND (
            (event_type = 'Payment' AND (qty <= 0 OR net_sales < 0))
            OR (event_type = 'Refund' AND (qty >= 0 OR net_sales > 0))
            OR ABS(net_sales - (gross_sales + discounts)) > 0.01
        )
    """
    bad_rows = con.execute(query, [day]).fetchone()[0]
    failed = bad_rows > 0
    detail = str(bad_rows) + " rows with wrong signs or wrong math"
    return make_result("row_consistency", failed, bad_rows, detail)


def check_new_values(con, day):
    ## values that never appeared in the last 28 days (new category, new payment type, ...)
    start = history_start(day)
    columns = ["category", "payment_method", "device_name", "store_id", "event_type"]
    found = []
    for col in columns:
        query = "SELECT DISTINCT " + col + " FROM sales WHERE sale_date = ? EXCEPT SELECT DISTINCT " + col + " FROM sales WHERE sale_date >= ? AND sale_date < ?"
        new_values = con.execute(query, [day, start, day]).fetchall()
        for row in new_values:
            found.append(col + "=" + str(row[0]))
    failed = len(found) > 0
    detail = "new values: " + ", ".join(found[:5])
    return make_result("new_values", failed, len(found), detail)


def run_all_checks(con, day):
    ## run the 6 checks for one day and return the results as a list
    results = []
    results.append(check_duplicates(con, day))
    results.append(check_missing_stores(con, day))
    results.append(check_price_outliers(con, day))
    results.append(check_null_values(con, day))
    results.append(check_row_consistency(con, day))
    results.append(check_new_values(con, day))
    return results