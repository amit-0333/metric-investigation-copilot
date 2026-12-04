import duckdb
import yaml

## small building blocks, each written only once
ORDERS = "COUNT(DISTINCT CASE WHEN event_type = 'Payment' THEN transaction_id END)"
REFUND_ORDERS = "COUNT(DISTINCT CASE WHEN event_type = 'Refund' THEN transaction_id END)"
UNITS = "SUM(CASE WHEN event_type = 'Payment' THEN qty ELSE 0 END)"
SALES = "SUM(CASE WHEN event_type = 'Payment' THEN net_sales ELSE 0 END)"

## the governed metrics: one SQL definition per metric
## revenue is net of refunds (refunds are negative rows)
METRICS = {
    "revenue": "SUM(net_sales)",
    "orders": ORDERS,
    "units": UNITS,
    "average_order_value": SALES + " / NULLIF(" + ORDERS + ", 0)",
    "refund_rate": REFUND_ORDERS + " * 1.0 / NULLIF(" + ORDERS + ", 0)",
    "items_per_order": UNITS + " * 1.0 / NULLIF(" + ORDERS + ", 0)",
}

## columns we are allowed to split a metric by
GROUP_COLUMNS = ["store_id", "city", "region", "category", "item", "payment_method", "device_name"]


def get_connection():
    ## open the saved database (read only) with a memory limit
    config = yaml.safe_load(open("config.yaml"))
    con = duckdb.connect(config["paths"]["database"], read_only=True)
    con.execute("SET memory_limit='" + config["duckdb"]["memory_limit"] + "'")
    return con


def get_metric(con, metric, group_by=None, start_date=None, end_date=None):
    ## returns one value per day (and per group if group_by is given)
    if metric not in METRICS:
        raise ValueError("unknown metric: " + metric)
    if group_by is not None and group_by not in GROUP_COLUMNS:
        raise ValueError("cannot group by: " + group_by)

    columns = "sale_date"
    if group_by is not None:
        columns = "sale_date, " + group_by

    where = "WHERE 1 = 1"
    params = []
    if start_date is not None:
        where = where + " AND sale_date >= ?"
        params.append(start_date)
    if end_date is not None:
        where = where + " AND sale_date <= ?"
        params.append(end_date)

    query = "SELECT " + columns + ", " + METRICS[metric] + " AS value FROM sales " + where
    query = query + " GROUP BY " + columns + " ORDER BY " + columns
    return con.execute(query, params).fetchdf()