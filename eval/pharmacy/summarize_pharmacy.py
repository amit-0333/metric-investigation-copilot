import pandas as pd

df = pd.read_csv("eval/results/pharmacy_days.csv")
df["failed_checks"] = df["failed_checks"].fillna("")
df["drivers"] = df["drivers"].fillna("")

print("days analysed:", len(df))
print(df["classification"].value_counts())

## how often each check failed
counts = {}
for text in df["failed_checks"]:
    if text != "":
        for name in text.split("; "):
            counts[name] = counts.get(name, 0) + 1
print("failed checks:", counts)

## days where price_outliers is the only failed check
price_only = df[df["failed_checks"] == "price_outliers"]
print("days where price_outliers is the only failed check:", len(price_only))
print("   of those, days with a big revenue change (abs z at least 3):", len(price_only[price_only["z_score"].abs() >= 3]))

## days with a failed check that is not price_outliers
others = df[(df["failed_checks"] != "") & (df["failed_checks"] != "price_outliers")]
print("days with another failed check:", len(others))
print(others[["date", "classification", "failed_checks"]].head(30).to_string())

## business changes
print("business_change days:")
print(df[df["classification"] == "business_change"][["date", "pct_change", "z_score", "drivers"]].to_string())