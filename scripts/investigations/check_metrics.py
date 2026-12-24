from src.metrics import get_connection, get_metric, METRICS

con = get_connection()

## 1. row counts by event type (report says 961389 payments and 9449 refunds)
print("1. ROWS BY EVENT TYPE")
print(con.execute("SELECT event_type, COUNT(*) AS num_rows FROM sales GROUP BY 1").fetchdf())

## 2. stores and regions
print("2. STORES PER REGION")
print(con.execute("SELECT region, COUNT(DISTINCT store_id) AS num_stores FROM sales GROUP BY 1 ORDER BY 1").fetchdf())

## 3. total of every metric over the whole period
print("3. TOTAL FOR EACH METRIC")
for name in METRICS:
    value = con.execute("SELECT " + METRICS[name] + " FROM sales").fetchone()[0]
    print(name, "=", value)

## 4. gross sales of payments in millions (report says 49.27)
print("4. GROSS SALES (PAYMENTS) IN MILLIONS")
print(con.execute("SELECT SUM(gross_sales) / 1000000 FROM sales WHERE event_type = 'Payment'").fetchone()[0])

## 5. first 7 days of revenue and orders
print("5. FIRST 7 DAYS")
print(get_metric(con, "revenue", end_date="2024-01-07"))
print(get_metric(con, "orders", end_date="2024-01-07"))

## 6. revenue by region
print("6. REVENUE BY REGION")
print(con.execute("SELECT region, ROUND(SUM(net_sales)) AS revenue FROM sales GROUP BY 1 ORDER BY 2 DESC").fetchdf())