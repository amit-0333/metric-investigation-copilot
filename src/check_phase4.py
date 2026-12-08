import duckdb
import yaml
from src.metrics import get_connection
from src.detect import load_settings, load_known_events
from src.findings import build_findings, save_findings

settings = load_settings()
events = load_known_events()

## part 1: two real days from the clean data
con = get_connection()
print("1. REAL DAYS (clean data)")
for day in ["2024-11-29", "2025-03-12"]:
    f = build_findings(con, "revenue", day, settings, events)
    print(day, "|", f["classification"], "| change:", f["pct_change"], "| z:", f["z_score"], "| event:", f["known_event"])
    print("   drivers:", f["drivers"], "| confidence:", f["confidence"], "| failed checks:", f["failed_checks"])
con.close()

## part 2: what-if test on a copy in memory (the real database is not changed)
## we delete all iPad POS rows on one normal day, like a checkout outage
config = yaml.safe_load(open("config.yaml"))
mem = duckdb.connect()
mem.execute("SET memory_limit='4GB'")
mem.execute("ATTACH '" + config["paths"]["database"] + "' AS src (READ_ONLY)")
mem.execute("CREATE TABLE sales AS SELECT * FROM src.sales")

day = "2025-03-12"
before = mem.execute("SELECT COUNT(*) FROM sales WHERE sale_date = ?", [day]).fetchone()[0]
mem.execute("DELETE FROM sales WHERE sale_date = ? AND device_name = 'iPad POS'", [day])
after = mem.execute("SELECT COUNT(*) FROM sales WHERE sale_date = ?", [day]).fetchone()[0]
print("2. WHAT-IF: DELETE iPad POS ON", day)
print("rows before:", before, "| rows after:", after)

f = build_findings(mem, "revenue", day, settings, events)
print("classification:", f["classification"], "| change:", f["pct_change"], "| z:", f["z_score"], "| flagged:", f["flagged"])
print("drivers:", f["drivers"], "| confidence:", f["confidence"])
print("orders vs revenue per order:", f["orders_vs_revenue_per_order"])
print("device_name segments:", f["segments"].get("device_name"))
print("failed checks:", f["failed_checks"])

save_findings(f, "eval/results/example_findings.json")
print("full JSON saved to eval/results/example_findings.json")