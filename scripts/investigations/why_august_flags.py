import pandas as pd
pd.options.display.float_format = "{:.3f}".format

calendar = pd.read_csv("data/raw/02_ground_truth_event_calendar.csv")
calendar["Date"] = pd.to_datetime(calendar["Date"])

## the three flagged dates and the same weekday one week before
dates = ["2024-07-30", "2024-08-06", "2024-08-05", "2024-08-12", "2025-07-27", "2025-08-03"]
rows = calendar[calendar["Date"].isin(pd.to_datetime(dates))]
print(rows.to_string())