import duckdb

sales_file = "data/raw/01_square_item_sales_detail_24mo.csv.gz"

con = duckdb.connect()
con.execute("SET memory_limit='4GB'")
con.execute("CREATE VIEW sales AS SELECT * FROM read_csv_auto('" + sales_file + "')")

## 1. values in the small columns
for col in ["Payment Method", "Device Name", "Event Type", "Category"]:
    print(col)
    print(con.execute('SELECT "' + col + '" AS value, COUNT(*) AS num_rows FROM sales GROUP BY 1 ORDER BY 2 DESC').fetchdf())

## 2. all 30 stores
print("STORES")
print(con.execute('SELECT "Location", COUNT(*) AS num_rows, ROUND(SUM("Net Sales")) AS net_sales FROM sales GROUP BY 1 ORDER BY 1').fetchdf().to_string())

## 3. sample refund rows
print("REFUND SAMPLE")
print(con.execute('SELECT * FROM sales WHERE "Qty" < 0 LIMIT 3').fetchdf().T)

## 4. dates with no sales
print("DATES WITH NO SALES")
print(con.execute("""
    SELECT d::DATE AS missing_date
    FROM range(DATE '2024-01-01', DATE '2026-01-01', INTERVAL 1 DAY) t(d)
    WHERE d::DATE NOT IN (SELECT DISTINCT "Date" FROM sales)
""").fetchdf())