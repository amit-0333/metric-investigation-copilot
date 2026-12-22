import glob
import duckdb
import pandas as pd
from src.quality_checks import check_price_outliers

con = duckdb.connect("data/processed/pharmacy.duckdb", read_only=True)

## 1. price outlier rate on about 25 days spread over the period (the check fails above 0.005)
print("1. PRICE OUTLIER RATE")
days = con.execute("SELECT DISTINCT sale_date FROM sales WHERE sale_date >= '2023-04-01' ORDER BY 1").fetchall()
days = [d[0].strftime("%Y-%m-%d") for d in days]
step = max(1, len(days) // 25)
for i in range(0, len(days), step):
    result = check_price_outliers(con, days[i])
    print(days[i], round(result["value"], 3), result["detail"])

## 2. the strange prices on one day, and how far they are from the usual price
day = "2025-11-07"
start = (pd.to_datetime(day) - pd.Timedelta(days=28)).strftime("%Y-%m-%d")
print("")
print("2. RATIO OF STRANGE PRICES ON", day)
query = """
WITH typical AS (
    SELECT item, MEDIAN(unit_price) AS typical_price
    FROM sales
    WHERE sale_date >= ? AND sale_date < ? AND event_type = 'Payment'
    GROUP BY item
)
SELECT
    CASE
        WHEN s.unit_price / t.typical_price < 0.2 THEN 'below 0.2 times usual'
        WHEN s.unit_price / t.typical_price < 0.5 THEN '0.2 to 0.5 times usual'
        WHEN s.unit_price / t.typical_price < 5 THEN '1.5 to 5 times usual'
        ELSE 'above 5 times usual'
    END AS bucket,
    COUNT(*) AS num_rows
FROM sales s JOIN typical t ON s.item = t.item
WHERE s.sale_date = ? AND ABS(s.unit_price / t.typical_price - 1) > 0.5
GROUP BY 1 ORDER BY 2 DESC
"""
print(con.execute(query, [start, day, day]).fetchdf())

print("")
print("3. TEN EXAMPLES")
query = """
WITH typical AS (
    SELECT item, MEDIAN(unit_price) AS typical_price, COUNT(DISTINCT unit_price) AS different_prices
    FROM sales
    WHERE sale_date >= ? AND sale_date < ? AND event_type = 'Payment'
    GROUP BY item
)
SELECT s.item, s.unit_price, t.typical_price, t.different_prices, s.qty
FROM sales s JOIN typical t ON s.item = t.item
WHERE s.sale_date = ? AND ABS(s.unit_price / t.typical_price - 1) > 0.5
LIMIT 10
"""
print(con.execute(query, [start, day, day]).fetchdf().to_string())

## 4. are the same drug codes sold in more than one unit?
files = glob.glob("data/raw/irpd/**/sales_processed.csv", recursive=True)
raw = "read_csv_auto('" + files[0] + "', sample_size=-1)"
print("")
print("4. DRUG CODES SOLD IN MORE THAN ONE UNIT")
query = """
WITH units AS (
    SELECT "DrugCode" AS code, COUNT(DISTINCT "Unit") AS n_units, COUNT(*) AS num_rows FROM RAW GROUP BY 1
)
SELECT
    COUNT(*) AS drug_codes,
    SUM(CASE WHEN n_units > 1 THEN 1 ELSE 0 END) AS codes_with_many_units,
    SUM(CASE WHEN n_units > 1 THEN num_rows ELSE 0 END) * 1.0 / SUM(num_rows) AS share_of_rows
FROM units
"""
print(con.execute(query.replace("RAW", raw)).fetchdf())