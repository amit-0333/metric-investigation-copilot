import glob
import duckdb

files = glob.glob("data/raw/irpd/**/sales_processed.csv", recursive=True)
sales_file = files[0]
db_path = "data/processed/pharmacy.duckdb"

con = duckdb.connect(db_path)
con.execute("SET memory_limit='4GB'")

## map the pharmacy columns to the same table layout the retail data uses
query = """
CREATE OR REPLACE TABLE sales AS
SELECT
    "Date" AS sale_date,
    "Time" AS sale_time,
    'Pharmacy' AS store_id,
    'Pharmacy' AS city,
    'Pharmacy' AS region,
    "Category" AS category,
    "DrugCode" || '|' || "Unit" AS item,
    "Unit" AS unit_name,
    "Quantity" AS qty,
    CAST("UnitPrice" AS DOUBLE) AS unit_price,
    CAST("TotalPrice" AS DOUBLE) AS gross_sales,
    0.0 AS discounts,
    CAST("TotalPrice" AS DOUBLE) AS net_sales,
    0.0 AS tax,
    CAST("TotalPrice" AS DOUBLE) AS total_collected,
    "InvoiceNumber" AS transaction_id,
    "PaymentType" AS payment_method,
    "ShiftPeriod" AS device_name,
    CAST(NULL AS VARCHAR) AS customer_id,
    'Payment' AS event_type,
    0.0 AS unit_cost,
    0.0 AS gross_profit
FROM read_csv_auto('SALES_FILE', sample_size=-1)
"""
con.execute(query.replace("SALES_FILE", sales_file))

print("rows loaded:", con.execute("SELECT COUNT(*) FROM sales").fetchone()[0])
print("distinct invoices:", con.execute("SELECT COUNT(DISTINCT transaction_id) FROM sales").fetchone()[0])
print("total revenue (IDR):", con.execute("SELECT SUM(net_sales) FROM sales").fetchone()[0])
print("date range:", con.execute("SELECT MIN(sale_date), MAX(sale_date) FROM sales").fetchone())

## check what TotalPrice means compared with Subtotal
raw = "read_csv_auto('" + sales_file + "', sample_size=-1)"
check = con.execute('SELECT SUM("TotalPrice"), SUM("Subtotal"), SUM(CASE WHEN "TotalPrice" = "Subtotal" THEN 1 ELSE 0 END), COUNT(*) FROM ' + raw).fetchone()
print("sum TotalPrice:", check[0], "| sum Subtotal:", check[1])
print("rows where TotalPrice equals Subtotal:", check[2], "of", check[3])