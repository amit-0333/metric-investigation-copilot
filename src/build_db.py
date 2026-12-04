import duckdb
import yaml

## read paths from config.yaml
config = yaml.safe_load(open("config.yaml"))
db_path = config["paths"]["database"]
sales_file = config["paths"]["raw_data"] + "/01_square_item_sales_detail_24mo.csv.gz"

con = duckdb.connect(db_path)
con.execute("SET memory_limit='4GB'")

## load the csv, rename columns to simple names, add store_id, city and region
query = """
CREATE OR REPLACE TABLE sales AS
SELECT
    *,
    CASE
        WHEN city IN ('Austin','Dallas','Houston','San Antonio','Atlanta','Miami','Orlando','Tampa','Charlotte','Nashville','Memphis') THEN 'South'
        WHEN city IN ('Phoenix','Denver','Seattle','Portland','Las Vegas','San Diego','Los Angeles','San Jose','Sacramento') THEN 'West'
        WHEN city IN ('Chicago','Detroit','Columbus','Minneapolis','Kansas City') THEN 'Midwest'
        WHEN city IN ('Boston','New York','Brooklyn','Philadelphia','Baltimore') THEN 'Northeast'
        ELSE 'Unknown'
    END AS region
FROM (
    SELECT
        "Date" AS sale_date,
        "Time" AS sale_time,
        "Category" AS category,
        "Item" AS item,
        "Qty" AS qty,
        "Unit Price" AS unit_price,
        "Gross Sales" AS gross_sales,
        "Discounts" AS discounts,
        "Net Sales" AS net_sales,
        "Tax" AS tax,
        "Total Collected" AS total_collected,
        "Transaction ID" AS transaction_id,
        "Payment Method" AS payment_method,
        "Device Name" AS device_name,
        "Customer ID" AS customer_id,
        "Event Type" AS event_type,
        "Unit Cost" AS unit_cost,
        "Gross Profit" AS gross_profit,
        split_part("Location", ' - ', 1) AS store_id,
        split_part("Location", ' - ', 2) AS city
    FROM read_csv_auto('SALES_FILE')
)
"""
query = query.replace("SALES_FILE", sales_file)
con.execute(query)

print("rows loaded:", con.execute("SELECT COUNT(*) FROM sales").fetchone()[0])
print("database saved to:", db_path)