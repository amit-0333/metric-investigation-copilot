import duckdb
import yaml
import pandas as pd

from src.metrics import get_metric
from src.detect import load_settings, detect_changes, apply_known_events, get_event_days
from src.quality_checks import check_price_outliers

DB_PATH = "data/processed/pharmacy.duckdb"
THRESHOLDS = [0.005, 0.01, 0.02, 0.03, 0.05]

pd.options.display.float_format = "{:.3f}".format


def make_con(use_unit):
    ## an in-memory copy of the pharmacy table. With use_unit, a product is the drug code plus its unit.
    con = duckdb.connect()
    con.execute("SET memory_limit='4GB'")
    con.execute("ATTACH '" + DB_PATH + "' AS src (READ_ONLY)")
    if use_unit:
        con.execute("CREATE TABLE sales AS SELECT * REPLACE (item || '|' || unit_name AS item) FROM src.sales")
    else:
        con.execute("CREATE TABLE sales AS SELECT * FROM src.sales")
    return con


settings = load_settings()
events = yaml.safe_load(open("config.yaml"))["known_events_idn"]

con_a = make_con(False)
rows = con_a.execute("SELECT DISTINCT sale_date FROM sales ORDER BY 1").fetchall()
all_days = [pd.to_datetime(r[0]) for r in rows]

## part 1: revenue flags with and without the holiday calendar
analysed = [d for d in all_days if d >= pd.to_datetime("2023-03-27")]
daily = get_metric(con_a, "revenue")
no_calendar = detect_changes(
    daily, weeks_back=settings["weeks_back"], z_threshold=settings["z_threshold"],
    min_pct_change=settings["min_pct_change"], history_days=settings["history_days"],
)
with_calendar = detect_changes(
    daily, weeks_back=settings["weeks_back"], z_threshold=settings["z_threshold"],
    min_pct_change=settings["min_pct_change"], history_days=settings["history_days"],
    ignore_days=get_event_days(events),
)
with_calendar = apply_known_events(with_calendar, events)
print("1. REVENUE FLAGS, days analysed:", len(analysed))
print("without any calendar:", int(no_calendar[no_calendar["sale_date"].isin(analysed)]["flagged"].sum()))
print("with the holiday calendar:", int(with_calendar[with_calendar["sale_date"].isin(analysed)]["flagged"].sum()))


## part 2: price outlier rate on every day, for both product definitions
def daily_rates(con):
    days = [d for d in all_days if d >= pd.to_datetime("2023-02-01")]
    rates = {}
    for d in days:
        rates[d] = check_price_outliers(con, d.strftime("%Y-%m-%d"))["value"]
    return pd.Series(rates)


def show(name, rates):
    calibration = rates[(rates.index >= "2023-04-01") & (rates.index <= "2023-12-31")]
    test = rates[rates.index >= "2024-01-01"]
    print("")
    print(name)
    print("calibration 2023: days", len(calibration), "| median", round(calibration.median(), 4), "| 90th", round(calibration.quantile(0.90), 4), "| 99th", round(calibration.quantile(0.99), 4), "| max", round(calibration.max(), 4))
    print("test 2024-2025: days", len(test), "| median", round(test.median(), 4), "| 90th", round(test.quantile(0.90), 4), "| 99th", round(test.quantile(0.99), 4), "| max", round(test.max(), 4))
    table = []
    for t in THRESHOLDS:
        table.append([t, round(100 * (calibration > t).mean(), 1), round(100 * (test > t).mean(), 1)])
    print(pd.DataFrame(table, columns=["threshold", "pct calibration days above", "pct test days above"]).to_string(index=False))


print("")
print("2. PRICE OUTLIER RATE (this takes a few minutes)")
show("A: product = drug code", daily_rates(con_a))
con_a.close()

con_b = make_con(True)
show("B: product = drug code + unit", daily_rates(con_b))