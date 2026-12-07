import pandas as pd
import yaml


def load_settings():
    ## read the detection settings from config.yaml
    config = yaml.safe_load(open("config.yaml"))
    return config["detection"]


def detect_changes(daily, weeks_back=4, z_threshold=3.0, min_pct_change=0.05, history_days=56):
    ## daily is a table with two columns: sale_date and value
    data = daily[["sale_date", "value"]].copy()
    data["sale_date"] = pd.to_datetime(data["sale_date"])
    data = data.set_index("sale_date")

    ## make sure every calendar day exists (closed days become empty)
    all_days = pd.date_range(data.index.min(), data.index.max())
    data = data.reindex(all_days)
    data.index.name = "sale_date"

    ## baseline = median of the same weekday in the last few weeks
    same_weekday = pd.DataFrame(index=data.index)
    for w in range(1, weeks_back + 1):
        same_weekday["week" + str(w)] = data["value"].shift(7 * w)
    data["baseline"] = same_weekday.median(axis=1)

    ## percent change compared to the baseline
    data["pct_change"] = data["value"] / data["baseline"] - 1

    ## normal variation = how much pct_change usually moves (past days only)
    past_changes = data["pct_change"].shift(1)
    data["normal_std"] = past_changes.rolling(history_days, min_periods=28).std()
    data["normal_std"] = data["normal_std"].replace(0, float("nan"))

    ## z score = how many "normal moves" away from the baseline
    data["z_score"] = data["pct_change"] / data["normal_std"]

    ## expected range for the day
    data["expected_low"] = data["baseline"] * (1 - z_threshold * data["normal_std"])
    data["expected_high"] = data["baseline"] * (1 + z_threshold * data["normal_std"])

    ## flag only if the change is big in both ways
    big_z = data["z_score"].abs() >= z_threshold
    big_pct = data["pct_change"].abs() >= min_pct_change
    data["flagged"] = big_z & big_pct

    ## direction of the change
    data["direction"] = "down"
    data.loc[data["pct_change"] > 0, "direction"] = "up"

    data = data.reset_index()
    return data

def load_known_events():
    ## read the known events list from config.yaml
    config = yaml.safe_load(open("config.yaml"))
    return config["known_events"]


def apply_known_events(result, known_events):
    ## result is the table from detect_changes
    result = result.copy()
    result["known_event"] = None

    ## write the event name on every day inside an event
    for event in known_events:
        start = pd.to_datetime(event["start"])
        end = pd.to_datetime(event["end"])
        in_event = (result["sale_date"] >= start) & (result["sale_date"] <= end)
        result.loc[in_event, "known_event"] = event["name"]

    ## keep the old flag, and make a new flag without known event days
    result["flagged_raw"] = result["flagged"]
    result["flagged"] = result["flagged_raw"] & result["known_event"].isna()
    return result