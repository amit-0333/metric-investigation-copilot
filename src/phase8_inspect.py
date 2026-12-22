import glob
import duckdb

## find the sales file inside the irpd folder
files = glob.glob("data/raw/irpd/**/sales_processed.csv", recursive=True)
if len(files) == 0:
    print("sales_processed.csv not found in data/raw/irpd")
    raise SystemExit
sales_file = files[0]
print("using:", sales_file)

con = duckdb.connect()
con.execute("SET memory_limit='4GB'")
con.execute("CREATE VIEW sales AS SELECT * FROM read_csv_auto('" + sales_file + "', sample_size=-1)")

## 1. row count
print("1. ROW COUNT")
print(con.execute("SELECT COUNT(*) FROM sales").fetchone()[0])

## 2. column names and types
print("2. COLUMNS")
columns = con.execute("DESCRIBE sales").fetchdf()
print(columns[["column_name", "column_type"]].to_string())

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
        print(col, con.execute('SELECT MIN("' + col + '"), MAX("' + col + '") FROM sales').fetchone())

## 6. duplicate rows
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
        print(col, con.execute('SELECT MIN("' + col + '"), MAX("' + col + '") FROM sales').fetchone())

## 8. values of the small columns (15 distinct values or less)
print("8. VALUES OF SMALL COLUMNS")
for col in columns["column_name"]:
    distinct = con.execute('SELECT COUNT(DISTINCT "' + col + '") FROM sales').fetchone()[0]
    if 1 < distinct <= 15:
        print(col)
        print(con.execute('SELECT "' + col + '" AS value, COUNT(*) AS num_rows FROM sales GROUP BY 1 ORDER BY 2 DESC').fetchdf().to_string())