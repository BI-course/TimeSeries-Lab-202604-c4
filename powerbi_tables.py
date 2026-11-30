"""
Builds the tables for our Power BI dashboard from the group's results.

Run it after nb3, nb4 and nb4b, because it reads the walk-forward predictions
they save in outputs/ and the 63-day forecast in data/forecast_basic.csv:

    python powerbi_tables.py

It writes three files to data/:
    powerbi_price_and_forecast.csv   last year of closing prices, then the 63-day forecast and range
    powerbi_method_comparison.csv    last year of out-of-sample one-day forecasts, one column per method
    powerbi_error_metrics.csv        RMSE, MAE, MAPE, R2, directional accuracy and DM test for each method
"""

import numpy as np
import pandas as pd

from tslab import config
from tslab.data import load_market_data
from tslab.features import make_dataset
from tslab.metrics import compare_models, diebold_mariano, dm_verdict

LAST_YEAR = 252
NAIVE = "Naive (no change)"

market = load_market_data(verbose=False)
dataset = make_dataset(market).dropna(subset=["target_return"])

classical = pd.read_csv(config.OUTPUT_DIR / "predictions_classical.csv", index_col=0, parse_dates=True)
ml = pd.read_csv(config.OUTPUT_DIR / "predictions_ml.csv", index_col=0, parse_dates=True)
ml = ml[["Ridge", "Gradient boosting"]]
predictions = {name: series for name, series in pd.concat([classical, ml], axis=1).items()}
predictions = {name: series.reindex(dataset.index) for name, series in predictions.items()}

# 1. Error metrics, every method scored on the same out-of-sample days
scores = compare_models(dataset, predictions, naive_name=NAIVE)
scored_rows = pd.concat(predictions, axis=1).dropna().index
actual = dataset.loc[scored_rows, "target_return"]
dm_rows = []
for name, series in predictions.items():
    statistic, p_value = diebold_mariano(actual, series.loc[scored_rows], np.zeros(len(scored_rows)))
    dm_rows.append({"DM statistic vs naive": statistic, "DM p-value": p_value,
                    "Verdict": dm_verdict(statistic, p_value)})
dm = pd.DataFrame([{"DM statistic vs naive": np.nan, "DM p-value": np.nan, "Verdict": "Benchmark"}] + dm_rows)
metrics = pd.concat([scores.reset_index(drop=True), dm], axis=1)
metrics.insert(0, "method", [NAIVE] + list(predictions))
family = {NAIVE: "Naive", "Ridge": "Machine learning", "Gradient boosting": "Machine learning"}
metrics.insert(1, "family", [family.get(m, "Classical") for m in metrics["method"]])
metrics["days_scored"] = len(scored_rows)
metrics["first_day"] = scored_rows.min().date()
metrics["last_day"] = scored_rows.max().date()
metrics.round(4).to_csv(config.DATA_DIR / "powerbi_error_metrics.csv", index=False)

# 2. Method comparison: predicted closing price for the day after each row, last year only
recent = scored_rows[-LAST_YEAR:]
next_day = market.index[market.index.get_indexer(recent) + 1]
comparison = pd.DataFrame({"date": next_day, "actual_close": dataset.loc[recent, "target_close"].values})
comparison[NAIVE] = dataset.loc[recent, "close"].values
for name, series in predictions.items():
    comparison[name] = dataset.loc[recent, "close"].values * np.exp(series.loc[recent].values)
comparison.set_index("date").round(4).to_csv(config.DATA_DIR / "powerbi_method_comparison.csv")

# 3. Last year of actual prices followed by the 63-day forecast and its 10-90% range
history = market["Close"].iloc[-LAST_YEAR:].rename("actual_close").to_frame()
forecast = pd.read_csv(config.DATA_DIR / "forecast_basic.csv", parse_dates=["date"]).set_index("date")
# Start the forecast line at the close it was made from, so the two lines meet on the chart
origin_day = pd.Timestamp(forecast["last_actual_date"].iloc[0])
origin_close = forecast["last_actual_close"].iloc[0]
forecast = forecast[["forecast_close", "lower_10", "upper_90"]]
forecast.loc[origin_day] = [origin_close] * 3
combined = history.join(forecast, how="outer").sort_index()
combined.index.name = "date"
combined.round(4).to_csv(config.DATA_DIR / "powerbi_price_and_forecast.csv")

print(metrics[["method", "RMSE ($)", "Out-of-sample R2 (returns)", "DM p-value", "Verdict"]].round(4).to_string(index=False))
print("Scored", len(scored_rows), "days from", scored_rows.min().date(), "to", scored_rows.max().date())
print("Saved powerbi_error_metrics.csv, powerbi_method_comparison.csv, powerbi_price_and_forecast.csv")
