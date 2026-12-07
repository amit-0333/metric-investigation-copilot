from src.metrics import get_connection

con = get_connection()

## 1. the duplicate groups on 2025-08-18
print("1. DUPLICATE GROUPS ON 2025-08-18")
query = """
SELECT transaction_id, sale_time, store_id, item, qty, net_sales, COUNT(*) AS times
FROM sales
WHERE sale_date = '2025-08-18'
GROUP BY transaction_id, sale_time, store_id, item, qty, net_sales
HAVING COUNT(*) > 1
ORDER BY times DESC
"""
print(con.execute(query).fetchdf().to_string())

## 2. the 10 days with the highest duplicate rate
print("2. TOP 10 DAYS BY DUPLICATE RATE")
query = """
WITH dups AS (
    SELECT sale_date, SUM(num - 1) AS dup_rows FROM (
        SELECT sale_date, COUNT(*) AS num FROM sales
        GROUP BY sale_date, transaction_id, sale_time, store_id, item, qty, net_sales
        HAVING COUNT(*) > 1
    ) GROUP BY sale_date
),
totals AS (
    SELECT sale_date, COUNT(*) AS total_rows FROM sales GROUP BY sale_date
)
SELECT t.sale_date, t.total_rows, COALESCE(d.dup_rows, 0) AS dup_rows,
       COALESCE(d.dup_rows, 0) * 1.0 / t.total_rows AS rate
FROM totals t LEFT JOIN dups d ON t.sale_date = d.sale_date
ORDER BY rate DESC
LIMIT 10
"""
print(con.execute(query).fetchdf())