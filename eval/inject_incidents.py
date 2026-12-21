import json
import random
import duckdb
import pandas as pd
import yaml

from src.detect import load_known_events, get_event_days

## the 10 incident types and their kind
INCIDENT_TYPES = {
    "device_outage": "business",
    "payment_outage": "business",
    "region_drop": "business",
    "category_stockout": "business",
    "discount_misconfig": "business",
    "duplicate_feed": "data",
    "missing_store_feed": "data",
    "price_error": "data",
    "customer_id_dropped": "data",
    "payment_label_change": "data",
}

REGIONS = ["South", "West", "Midwest", "Northeast"]


def make_world_connection():
    ## copy the real sales table into memory, so the real database is never changed
    config = yaml.safe_load(open("config.yaml"))
    con = duckdb.connect()
    con.execute("SET memory_limit='4GB'")
    con.execute("ATTACH '" + config["paths"]["database"] + "' AS src (READ_ONLY)")
    con.execute("CREATE TABLE sales AS SELECT * FROM src.sales")
    con.execute("DETACH src")
    return con


def get_blocked_days(known_events):
    ## event days and the 2 days after them cannot hold incidents
    blocked = set()
    for day in get_event_days(known_events):
        for extra in range(0, 3):
            blocked.add(day + pd.Timedelta(days=extra))
    return blocked


def pick_windows(rng, types_list, blocked, first_day="2024-03-01", last_day="2025-12-20", min_gap=21):
    ## choose the dates of each incident, far away from each other and from events
    all_days = list(pd.date_range(first_day, last_day))
    windows = []
    for incident_type in types_list:
        length = 1
        if INCIDENT_TYPES[incident_type] == "business":
            length = rng.choice([1, 2, 3])

        placed = False
        for attempt in range(5000):
            start_index = rng.randrange(0, len(all_days) - length + 1)
            days = all_days[start_index:start_index + length]

            ## no blocked day inside the window
            has_blocked = False
            for d in days:
                if d in blocked:
                    has_blocked = True
            if has_blocked:
                continue

            ## far enough from every other window
            ok = True
            for other in windows:
                far_after = (days[0] - other["days"][-1]).days >= min_gap
                far_before = (other["days"][0] - days[-1]).days >= min_gap
                if not (far_after or far_before):
                    ok = False
            if not ok:
                continue

            windows.append({"type": incident_type, "days": days})
            placed = True
            break

        if not placed:
            raise ValueError("could not place incident: " + incident_type)
    return windows


def apply_incident(con, incident_type, day_texts, rng):
    ## change the data inside the in-memory table, and return the hidden answer
    details = {"target": None, "expected_driver": None, "expected_check": None, "expected_main_driver": None}

    if incident_type == "device_outage":
        for d in day_texts:
            con.execute("DELETE FROM sales WHERE sale_date = ? AND device_name = 'iPad POS'", [d])
        details["target"] = "iPad POS"
        details["expected_driver"] = "device_name = iPad POS"

    elif incident_type == "payment_outage":
        for d in day_texts:
            con.execute("DELETE FROM sales WHERE sale_date = ? AND payment_method = 'Cash'", [d])
        details["target"] = "Cash"
        details["expected_driver"] = "payment_method = Cash"

    elif incident_type == "region_drop":
        region = rng.choice(REGIONS)
        salt = str(rng.randrange(1000))
        for d in day_texts:
            con.execute("DELETE FROM sales WHERE sale_date = ? AND region = ? AND hash(transaction_id || ?) % 100 < 60", [d, region, salt])
        details["target"] = region
        details["expected_driver"] = "region = " + region

    elif incident_type == "category_stockout":
        rows = con.execute("SELECT DISTINCT category FROM sales ORDER BY 1").fetchall()
        categories = [row[0] for row in rows]
        category = rng.choice(categories)
        for d in day_texts:
            con.execute("DELETE FROM sales WHERE sale_date = ? AND category = ?", [d, category])
        details["target"] = category
        details["expected_driver"] = "category = " + category

    elif incident_type == "discount_misconfig":
        ## every payment gets 30 percent off, so orders stay the same but revenue per order drops
        for d in day_texts:
            con.execute("""
                UPDATE sales SET
                    discounts = net_sales * 0.7 - gross_sales,
                    tax = tax * 0.7,
                    total_collected = total_collected * 0.7,
                    gross_profit = net_sales * 0.7 - qty * unit_cost,
                    net_sales = net_sales * 0.7
                WHERE sale_date = ? AND event_type = 'Payment'
            """, [d])
        details["target"] = "all payments"
        details["expected_main_driver"] = "revenue_per_order"

    elif incident_type == "duplicate_feed":
        ## 20 percent of the day's transactions are loaded twice
        for d in day_texts:
            con.execute("INSERT INTO sales SELECT * FROM sales WHERE sale_date = ? AND hash(transaction_id || 'dup') % 100 < 20", [d])
        details["target"] = "20 percent of transactions"
        details["expected_check"] = "duplicates"

    elif incident_type == "missing_store_feed":
        rows = con.execute("SELECT DISTINCT store_id FROM sales ORDER BY 1").fetchall()
        stores = [row[0] for row in rows]
        store = rng.choice(stores)
        for d in day_texts:
            con.execute("DELETE FROM sales WHERE sale_date = ? AND store_id = ?", [d, store])
        details["target"] = store
        details["expected_check"] = "missing_stores"

    elif incident_type == "price_error":
        rows = con.execute("SELECT DISTINCT item FROM sales ORDER BY 1").fetchall()
        items = [row[0] for row in rows]
        item = rng.choice(items)
        for d in day_texts:
            con.execute("""
                UPDATE sales SET
                    unit_price = unit_price * 10,
                    gross_sales = gross_sales * 10,
                    discounts = discounts * 10,
                    tax = tax * 10,
                    total_collected = total_collected * 10,
                    gross_profit = net_sales * 10 - qty * unit_cost,
                    net_sales = net_sales * 10
                WHERE sale_date = ? AND item = ?
            """, [d, item])
        details["target"] = item
        details["expected_check"] = "price_outliers"

    elif incident_type == "customer_id_dropped":
        for d in day_texts:
            con.execute("UPDATE sales SET customer_id = NULL WHERE sale_date = ?", [d])
        details["target"] = "customer_id"
        details["expected_check"] = "null_values"

    elif incident_type == "payment_label_change":
        for d in day_texts:
            con.execute("UPDATE sales SET payment_method = 'Wallet' WHERE sale_date = ? AND payment_method = 'Other'", [d])
        details["target"] = "Other renamed to Wallet"
        details["expected_check"] = "new_values"

    else:
        raise ValueError("unknown incident type: " + incident_type)

    return details


def build_world(seed, per_type=2):
    ## plant the incidents, save the hidden log, and return the changed data
    rng = random.Random(seed)
    known_events = load_known_events()
    blocked = get_blocked_days(known_events)

    types_list = []
    for incident_type in INCIDENT_TYPES:
        for i in range(per_type):
            types_list.append(incident_type)
    rng.shuffle(types_list)

    windows = pick_windows(rng, types_list, blocked)
    windows.sort(key=lambda w: w["days"][0])

    con = make_world_connection()
    log = []
    number = 0
    for window in windows:
        number = number + 1
        day_texts = [d.strftime("%Y-%m-%d") for d in window["days"]]
        details = apply_incident(con, window["type"], day_texts, rng)
        entry = {
            "incident_id": "S" + str(seed) + "-" + str(number).zfill(2),
            "type": window["type"],
            "kind": INCIDENT_TYPES[window["type"]],
            "days": day_texts,
        }
        entry.update(details)
        log.append(entry)

    ## the hidden log: only the scoring code reads this file
    path = "eval/results/incident_log_seed" + str(seed) + ".json"
    file = open(path, "w")
    json.dump(log, file, indent=2)
    file.close()
    return con, log