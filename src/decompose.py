import pandas as pd
from src.metrics import METRICS, GROUP_COLUMNS

## metrics that can be added up across segments
ADDITIVE_METRICS = ["revenue", "orders", "units"]


def get_baseline_dates(con, target_day, weeks_back=4):
    ## same weekday in the last few weeks, keep only days that have sales
    target = pd.to_datetime(target_day)
    dates = []
    for w in range(1, weeks_back + 1):
        day = target - pd.Timedelta(days=7 * w)
        day_text = day.strftime("%Y-%m-%d")
        rows = con.execute("SELECT COUNT(*) FROM sales WHERE sale_date = ?", [day_text]).fetchone()[0]
        if rows > 0:
            dates.append(day_text)
    return dates


def get_values_by_date(con, metric, dates, group_by=None):
    ## metric value for each date (and for each segment if group_by is given)
    placeholders = ", ".join(["?"] * len(dates))
    if group_by is None:
        query = "SELECT sale_date, " + METRICS[metric] + " AS value FROM sales"
        query = query + " WHERE sale_date IN (" + placeholders + ") GROUP BY sale_date"
    else:
        query = "SELECT sale_date, " + group_by + " AS segment, " + METRICS[metric] + " AS value FROM sales"
        query = query + " WHERE sale_date IN (" + placeholders + ") GROUP BY sale_date, " + group_by
    data = con.execute(query, dates).fetchdf()
    data["sale_date"] = pd.to_datetime(data["sale_date"]).dt.strftime("%Y-%m-%d")
    return data


def decompose_by_segment(con, metric, group_by, target_day, weeks_back=4, top_n=5):
    if metric not in ADDITIVE_METRICS:
        raise ValueError("decomposition only works for: " + ", ".join(ADDITIVE_METRICS))
    if group_by not in GROUP_COLUMNS:
        raise ValueError("cannot group by: " + group_by)

    target_day = str(target_day)
    baseline_dates = get_baseline_dates(con, target_day, weeks_back)
    if len(baseline_dates) == 0:
        raise ValueError("no baseline days found for " + target_day)

    ## one table: rows are segments, columns are dates
    data = get_values_by_date(con, metric, [target_day] + baseline_dates, group_by)
    table = data.pivot_table(index="segment", columns="sale_date", values="value", aggfunc="sum").fillna(0)
    if target_day not in table.columns:
        table[target_day] = 0

    result = pd.DataFrame(index=table.index)
    result["value"] = table[target_day]
    result["baseline"] = table[baseline_dates].median(axis=1)
    result["change"] = result["value"] - result["baseline"]

    total_change = result["change"].sum()
    total_baseline = result["baseline"].sum()

    ## share of the total change, and share of the normal total
    if total_change == 0:
        result["change_share"] = 0.0
    else:
        result["change_share"] = result["change"] / total_change
    if total_baseline == 0:
        result["baseline_share"] = 0.0
    else:
        result["baseline_share"] = result["baseline"] / total_baseline

    ## a driver explains a big part of the change, much more than its normal size
    big_share = result["change_share"] >= 0.4
    more_than_normal = result["change_share"] >= 2 * result["baseline_share"]
    result["is_driver"] = big_share & more_than_normal

    result["abs_change"] = result["change"].abs()
    result = result.sort_values("abs_change", ascending=False).head(top_n)
    result = result.drop(columns=["abs_change"])
    return result.reset_index()


def split_orders_vs_aov(con, target_day, weeks_back=4):
    ## split the revenue change into: fewer/more orders, and smaller/bigger revenue per order
    target_day = str(target_day)
    baseline_dates = get_baseline_dates(con, target_day, weeks_back)
    if len(baseline_dates) == 0:
        raise ValueError("no baseline days found for " + target_day)
    all_dates = [target_day] + baseline_dates

    revenue = get_values_by_date(con, "revenue", all_dates).set_index("sale_date")["value"]
    orders = get_values_by_date(con, "orders", all_dates).set_index("sale_date")["value"]

    revenue_today = float(revenue.get(target_day, 0))
    orders_today = float(orders.get(target_day, 0))
    revenue_base = float(revenue[revenue.index.isin(baseline_dates)].median())
    orders_base = float(orders[orders.index.isin(baseline_dates)].median())

    revenue_per_order_base = 0.0
    if orders_base > 0:
        revenue_per_order_base = revenue_base / orders_base

    ## the two effects always add up to the total revenue change
    revenue_change = revenue_today - revenue_base
    orders_effect = (orders_today - orders_base) * revenue_per_order_base
    per_order_effect = revenue_change - orders_effect

    main_driver = "revenue_per_order"
    if abs(orders_effect) >= abs(per_order_effect):
        main_driver = "orders"

    return {
        "revenue_change": round(revenue_change, 2),
        "orders_today": orders_today,
        "orders_baseline": orders_base,
        "orders_effect": round(orders_effect, 2),
        "revenue_per_order_effect": round(per_order_effect, 2),
        "main_driver": main_driver,
    }

def scan_segments(con, metric, target_day, weeks_back, dimensions, min_share, drop_gap, small_share=None, small_gap=None):
    ## find segments that fell much more than the total did
    alerts = []
    for dimension in dimensions:
        table = decompose_by_segment(con, metric, dimension, target_day, weeks_back, top_n=1000)
        total_value = table["value"].sum()
        total_baseline = table["baseline"].sum()
        if total_baseline <= 0:
            continue
        total_pct = total_value / total_baseline - 1

        for i in range(len(table)):
            row = table.iloc[i]
            if row["baseline"] <= 0:
                continue
            ## tiny segments are too noisy, skip them
            if row["baseline_share"] < min_share:
                continue

            ## small segments are noisier, so they need a bigger drop
            needed_gap = drop_gap
            if small_share is not None and small_gap is not None:
                if row["baseline_share"] < small_share:
                    needed_gap = small_gap

            segment_pct = row["value"] / row["baseline"] - 1
            gap = segment_pct - total_pct
            if gap <= -needed_gap:
                alerts.append({
                    "dimension": dimension,
                    "segment": str(row["segment"]),
                    "segment_pct": round(float(segment_pct), 3),
                    "total_pct": round(float(total_pct), 3),
                    "gap": round(float(gap), 3),
                })
    return alerts