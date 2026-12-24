import duckdb
import yaml
import pandas as pd

from src.quality_checks import check_new_values

pd.options.display.float_format = "{:.2f}".format
pd.options.display.width = 200

df = pd.read_csv("eval/results/pharmacy_days.csv")
df["drivers"] = df["drivers"].fillna("")
df["failed_checks"] = df["failed_checks"].fillna("")
df["date"] = pd.to_datetime(df["date"])
events = yaml.safe_load(open("config.yaml"))["known_events_idn"]
con = duckdb.connect("data/processed/pharmacy.duckdb", read_only=True)

## 1. the revenue-level alarms (z at least 3): how far from the nearest holiday?
business = df[df["classification"] == "business_change"]
revenue_alarms = business[business["z_score"].abs() >= 3]
print("1. REVENUE-LEVEL ALARMS:", len(revenue_alarms), "| segment-only alarms:", len(business) - len(revenue_alarms))
rows = []
for i in range(len(revenue_alarms)):
    r = revenue_alarms.iloc[i]
    after = None
    before = None
    for e in events:
        end = pd.to_datetime(e["end"])
        start = pd.to_datetime(e["start"])
        if end <= r["date"]:
            gap = (r["date"] - end).days
            if after is None or gap < after[0]:
                after = (gap, e["name"])
        if start >= r["date"]:
            gap = (start - r["date"]).days
            if before is None or gap < before[0]:
                before = (gap, e["name"])
    rows.append([r["date"].strftime("%Y-%m-%d"), r["date"].day_name(), r["pct_change"], r["z_score"], str(after), str(before)])
print(pd.DataFrame(rows, columns=["date", "weekday", "pct_change", "z", "days since last holiday", "days to next holiday"]).to_string(index=False))

## 2. what the segment alarms name
print("")
print("2. SEGMENT ALARMS BY DIMENSION")
counts = {}
segment_only = business[business["z_score"].abs() < 3]
for text in segment_only["drivers"]:
    for part in text.split("; "):
        if part != "":
            name = part.split(" = ")[0]
            counts[name] = counts.get(name, 0) + 1
print(counts)

## 3. how big is the card segment? (lines per day, by quarter)
print("")
print("3. CARD PAYMENTS BY QUARTER")
query = """
SELECT date_trunc('quarter', sale_date) AS quarter,
       COUNT(DISTINCT sale_date) AS days,
       SUM(CASE WHEN payment_method = 'KARTU' THEN 1 ELSE 0 END) * 1.0 / COUNT(DISTINCT sale_date) AS card_lines_per_day,
       100.0 * SUM(CASE WHEN payment_method = 'KARTU' THEN net_sales ELSE 0 END) / SUM(net_sales) AS card_pct_of_revenue
FROM sales GROUP BY 1 ORDER BY 1
"""
print(con.execute(query).fetchdf().to_string(index=False))

## 4. the 5 data alarms
print("")
print("4. THE DATA ALARMS")
for d in df[df["classification"] == "data_issue"]["date"]:
    print(d.strftime("%Y-%m-%d"), check_new_values(con, d.strftime("%Y-%m-%d"))["detail"])