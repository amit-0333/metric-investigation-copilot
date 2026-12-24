import duckdb
import json

## file paths (change the name if yours is different)
sales_file = "data/raw/01_square_item_sales_detail_24mo.csv.gz"
calendar_file = "data/raw/02_ground_truth_event_calendar.csv"
report_file = "data/raw/05_validation_report.json"

## connect to duckdb and limit memory
con = duckdb.connect()
con.execute("SET memory_limit='4GB'")

## make a view so we can use SQL on the sales file
con.execute("CREATE VIEW sales AS SELECT * FROM read_csv_auto('" + sales_file + "')")

## 1. row count
print("1. ROW COUNT")
print(con.execute("SELECT COUNT(*) FROM sales").fetchone()[0])

## 2. column names and types
print("2. COLUMNS")
columns = con.execute("DESCRIBE sales").fetchdf()
print(columns[["column_name", "column_type"]])

## 3. sample rows
print("3. SAMPLE ROWS")
print(con.execute("SELECT * FROM sales LIMIT 3").fetchdf().T)

## 4. nulls and distinct values for every column
print("4. NULLS AND DISTINCT VALUES")
for col in columns["column_name"]:
    nulls = con.execute('SELECT COUNT(*) FROM sales WHERE "' + col + '" IS NULL').fetchone()[0]
    distinct = con.execute('SELECT COUNT(DISTINCT "' + col + '") FROM sales').fetchone()[0]
    print(col, "| nulls:", nulls, "| distinct:", distinct)

## 5. date range
print("5. DATE RANGE")
for col in columns["column_name"]:
    if "date" in col.lower():
        result = con.execute('SELECT MIN("' + col + '"), MAX("' + col + '") FROM sales').fetchone()
        print(col, result)

## 6. fully duplicate rows
print("6. DUPLICATE ROWS")
total = con.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
unique = con.execute("SELECT COUNT(*) FROM (SELECT DISTINCT * FROM sales)").fetchone()[0]
print("duplicate rows:", total - unique)

## 7. min and max of number columns
print("7. NUMBER COLUMNS MIN AND MAX")
for i in range(len(columns)):
    col = columns["column_name"][i]
    col_type = columns["column_type"][i]
    if "INT" in col_type or "DOUBLE" in col_type or "DECIMAL" in col_type:
        result = con.execute('SELECT MIN("' + col + '"), MAX("' + col + '") FROM sales').fetchone()
        print(col, result)

## 8. event calendar
print("8. EVENT CALENDAR")
calendar = con.execute("SELECT * FROM read_csv_auto('" + calendar_file + "')").fetchdf()
print(calendar.head())
print("rows:", len(calendar))

## 9. validation report
print("9. VALIDATION REPORT")
file = open(report_file)
report = json.load(file)
print(json.dumps(report, indent=2))