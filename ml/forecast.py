# ML forecasting: guess next month's sales from past sales.
# And always show how wrong the guess was last time.
import os
import sys

# Let this file run on its own: python ml/forecast.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from agents.analyst import inr
from utils.festivals import is_festival

# The honest line. It goes in every forecast output, no exceptions.
HONESTY_LINE = ("A forecast is a guess with an error bar. "
                "Any score without a time-based holdout is a lie.")

# How many days to test on. The most recent days only, never random days.
HOLDOUT_DAYS = 14
# A day is split from the next block if the gap is longer than this.
BLOCK_GAP_DAYS = 30
# A single bill that is more than half of its day is a one-off, not a trend.
BIG_BILL_SHARE = 0.5


def _daily_series(clean, value_col="amount"):
    # Dated rows only. Group by day, sum the value. Returns the biggest
    # unbroken block of days, as a calendar series with 0 on missing days.
    dated = clean[clean["date"].notna()].copy()
    if len(dated) == 0:
        return None, {}
    dated["day"] = pd.to_datetime(dated["date"]).dt.date
    daily = dated.groupby("day")[value_col].sum().sort_index()
    days = list(daily.index)
    # Split into blocks where the gap between selling days is over 30 days.
    # A lone date far from the rest is usually a misread date, not real history.
    blocks, start = [], 0
    for i in range(1, len(days) + 1):
        if i == len(days) or (days[i] - days[i - 1]).days > BLOCK_GAP_DAYS:
            blocks.append(days[start:i])
            start = i
    best = max(blocks, key=len)
    # Calendar days in the block. Days with no rows are 0 sales, not missing.
    full = pd.date_range(best[0], best[-1], freq="D")
    series = daily.reindex([d.date() for d in full], fill_value=0.0)
    series.index = pd.to_datetime(series.index)
    info = {"n_days": int(len(series)), "start": str(series.index[0].date()),
            "end": str(series.index[-1].date()),
            "monthly_points": int(len(set((d.year, d.month)
                                          for d in series.index)))}
    return series, info


def _big_bill_days(clean):
    # Days where one single bill is more than half of the day's sales AND
    # much bigger than a normal day. A bulk bill is a one-off. A quiet day
    # with one small bill is not a bulk bill — it is just a quiet day.
    dated = clean[clean["date"].notna()].copy()
    if len(dated) == 0 or "bill_no" not in dated.columns:
        return []
    dated["day"] = pd.to_datetime(dated["date"]).dt.date
    daily_total = dated.groupby("day")["amount"].sum()
    normal_day = float(daily_total.median())
    out = []
    for day, part in dated.groupby("day"):
        total = float(part["amount"].sum())
        if total <= 0:
            continue
        biggest = float(part.groupby("bill_no")["amount"].sum().max())
        if biggest > BIG_BILL_SHARE * total and biggest > 5 * normal_day:
            out.append((pd.Timestamp(day), biggest, total))
    return out


def _fix_big_bill_days(series, big_days):
    # Replace a one-off bulk day with the normal value for that weekday.
    # The day stays in the calendar, but the spike does not teach the model.
    fixed = series.copy()
    notes = []
    for day, biggest, total in big_days:
        if day not in fixed.index:
            continue
        same_weekday = fixed[fixed.index.dayofweek == day.dayofweek]
        same_weekday = same_weekday[same_weekday.index != day]
        normal = float(same_weekday.median()) if len(same_weekday) else 0.0
        fixed.loc[day] = normal
        notes.append(f"{day.date()}: one bill of {inr(biggest)} was "
                     f"{biggest / total:.0%} of the day, so the day was set "
                     f"to the normal weekday value {inr(normal)}")
    return fixed, notes


def _mape_mae(actual, predicted):
    # MAPE in % and MAE in rupees, on the holdout only. Days with 0 sales
    # cannot go in MAPE (no division by 0), but they count in MAE.
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    mae = float(np.mean(np.abs(actual - predicted)))
    mask = actual > 0
    if mask.sum():
        mape = float(np.mean(np.abs(actual[mask] - predicted[mask])
                             / actual[mask]) * 100)
    else:
        mape = None
    return mape, mae


def _seasonal_naive(series, horizon):
    # Same weekday last week. The simplest forecast, and the honest baseline.
    values = list(series.values)
    out = []
    for _ in range(horizon):
        # The day 7 days before the day being forecast.
        out.append(values[len(values) - 7])
        values.append(out[-1])
    return np.array(out, dtype=float)


def _naive_with_trend(series, horizon):
    # Seasonal-naive, plus the recent trend. Forecast = same weekday last week,
    # moved up or down by how fast sales have been rising or falling lately.
    last30 = series.values[-30:]
    x = np.arange(len(last30))
    slope = float(np.polyfit(x, last30, 1)[0]) if len(last30) > 1 else 0.0
    values = list(series.values)
    out = []
    for _ in range(horizon):
        base = values[len(values) - 7]
        out.append(max(0.0, base + slope * 7))
        values.append(out[-1])
    return np.array(out, dtype=float)


def _make_features(values, dates):
    # Lag features: sales 1, 7 and 14 days ago. Rolling means: last 7 and 28 days.
    # Calendar: day of week, weekend, month. Festival flag. Price-change flag
    # is added by the caller when a top product price is known (else all 0).
    data = pd.DataFrame({"value": values}, index=dates)
    data["lag1"] = data["value"].shift(1)
    data["lag7"] = data["value"].shift(7)
    data["lag14"] = data["value"].shift(14)
    data["roll7"] = data["value"].shift(1).rolling(7).mean()
    data["roll28"] = data["value"].shift(1).rolling(28).mean()
    data["dow"] = data.index.day_of_week
    data["weekend"] = (data.index.day_of_week >= 5).astype(int)
    data["month"] = data.index.month
    data["festival"] = [1 if is_festival(d) else 0 for d in data.index]
    data["price_change"] = 0
    return data


def _lgbm_fit_predict(train_values, train_dates, horizon_dates):
    # Fit LightGBM on the past, predict the next days one by one.
    # Each new prediction becomes the lag for the next day. Small settings:
    # the data is small, so the model must stay small too.
    from lightgbm import LGBMRegressor

    feats = _make_features(train_values, train_dates)
    feats = feats.dropna().reset_index(drop=True)
    cols = ["lag1", "lag7", "lag14", "roll7", "roll28", "dow", "weekend",
            "month", "festival", "price_change"]
    model = LGBMRegressor(n_estimators=100, learning_rate=0.05, num_leaves=15,
                          min_child_samples=10, random_state=42, verbose=-1)
    model.fit(feats[cols], feats["value"])
    # Predict the future, one day at a time, using past predictions as lags.
    history = list(train_values)
    future_dates = list(horizon_dates)
    out = []
    for i, day in enumerate(future_dates):
        window = history + out
        row = {}
        row["lag1"] = window[-1]
        row["lag7"] = window[-7] if len(window) >= 7 else window[0]
        row["lag14"] = window[-14] if len(window) >= 14 else window[0]
        row["roll7"] = float(np.mean(window[-7:]))
        row["roll28"] = float(np.mean(window[-28:]))
        row["dow"] = day.day_of_week
        row["weekend"] = 1 if day.day_of_week >= 5 else 0
        row["month"] = day.month
        row["festival"] = 1 if is_festival(day) else 0
        row["price_change"] = 0
        pred = float(model.predict(pd.DataFrame([row], columns=cols))[0])
        out.append(max(0.0, pred))
    return np.array(out, dtype=float)


def _ets_forecast(train_values, horizon):
    # ETS (error-trend-seasonal) from statsmodels. Needs 60+ days of
    # history to fit a weekly season. One more candidate to compare.
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    model = ExponentialSmoothing(train_values, trend="add",
                                 seasonal="add", seasonal_periods=7,
                                 initialization_method="estimated")
    fit = model.fit()
    return np.maximum(0.0, np.asarray(fit.forecast(horizon), dtype=float))


def _holdout_score(series, holdout_days, method):
    # Score one method on the most recent days only. Train on the past,
    # test on the last days. Never a random split — the future must be
    # tested on the future.
    train = series.iloc[:-holdout_days]
    actual = series.iloc[-holdout_days:].values.astype(float)
    if method == "seasonal_naive":
        # Same weekday last week, from the training data.
        pred = []
        values = list(train.values)
        for _ in range(holdout_days):
            pred.append(values[len(values) - 7])
            values.append(pred[-1])
        return np.array(pred, dtype=float), actual
    if method == "naive_plus_trend":
        pred = _naive_with_trend(train, holdout_days)
        return pred, actual
    if method == "lightgbm":
        pred = _lgbm_fit_predict(train.values, train.index,
                                 series.index[-holdout_days:])
        return pred, actual
    if method == "ets":
        pred = _ets_forecast(train.values, holdout_days)
        return pred, actual
    if method == "arima":
        # Lazy import: arima_baseline imports from this file, so importing
        # it at the top would be a circle. By now this module is loaded.
        from ml.arima_baseline import arima_holdout_score

        scored = arima_holdout_score(series, holdout_days)
        return scored["pred"], actual
    raise ValueError(f"unknown method: {method}")


def _pick_method(series, holdout_days):
    # Compare the candidates on the holdout. The winner is picked by holdout
    # error, never by training score. The baseline is always shown.
    n = len(series)
    candidates = ["seasonal_naive"]
    if n >= 30:
        candidates.append("naive_plus_trend")
        candidates.append("arima")
    if n >= 60:
        candidates.append("lightgbm")
        candidates.append("ets")
    # Candidates are independent; run them side by side so the owner
    # is not staring at a spinner. Same scores, same winner.
    from concurrent.futures import ThreadPoolExecutor

    def _score(method):
        try:
            pred, actual = _holdout_score(series, holdout_days, method)
            mape, mae = _mape_mae(actual, pred)
            return method, {"mape": mape, "mae": mae, "pred": pred,
                            "actual": actual}
        except Exception as error:
            return method, {"error": str(error)}

    with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
        scores = dict(pool.map(_score, candidates))
    good = {m: s for m, s in scores.items() if "mape" in s and s["mape"] is not None}
    if not good:
        return "seasonal_naive", scores, None
    # The baseline is seasonal-naive. If nothing beats it, use it and say so.
    best = min(good, key=lambda m: good[m]["mape"])
    return best, scores, good


def forecast_series(series, horizon_days=31, label="sales"):
    # Forecast one daily series (sales in rupees, or units of one product).
    # Returns a dict: the forecast, the range, and the honest holdout score.
    info = {"n_days": int(len(series)),
            "monthly_points": int(len(set((d.year, d.month)
                                          for d in series.index)))}
    if info["monthly_points"] < 3:
        return {"status": "no_forecast",
                "reason": (f"Only {info['monthly_points']} month(s) of history. "
                           "History is too short for a forecast."),
                "honesty_line": HONESTY_LINE, **info}
    if info["n_days"] < 14:
        return {"status": "no_forecast",
                "reason": (f"Only {info['n_days']} days of sales. "
                           "History is too short for a forecast."),
                "honesty_line": HONESTY_LINE, **info}
    holdout_days = HOLDOUT_DAYS if len(series) >= 60 else 7
    best, scores, good = _pick_method(series, holdout_days)
    baseline = scores.get("seasonal_naive", {})
    chosen = good[best]
    # The range comes from the spread of past errors on the holdout.
    # Daily band: prediction + p10/p90 of the daily residuals, for the chart.
    # Monthly range: daily errors partly cancel over a month, so the monthly
    # error is the daily error times the square root of the number of days.
    # Adding up 31 daily worst cases would be a dishonest, useless range.
    residuals = chosen["actual"] - chosen["pred"]
    low_q, high_q = float(np.percentile(residuals, 10)), \
        float(np.percentile(residuals, 90))
    resid_std = float(np.std(residuals))
    # Forecast the next days with the winning method.
    future_dates = pd.date_range(series.index[-1] + pd.Timedelta(days=1),
                                 periods=horizon_days, freq="D")
    if best == "lightgbm":
        pred = _lgbm_fit_predict(series.values, series.index, future_dates)
    elif best == "naive_plus_trend":
        pred = _naive_with_trend(series, horizon_days)
    elif best == "ets":
        pred = _ets_forecast(series.values, horizon_days)
    elif best == "arima":
        from ml.arima_baseline import _arima_predict

        pred = _arima_predict(series.values, horizon_days)
    else:
        pred = _seasonal_naive(series, horizon_days)
    low = np.maximum(0.0, pred + low_q)
    high = np.maximum(0.0, pred + high_q)
    monthly_total = float(pred.sum())
    monthly_spread = 1.28 * resid_std * (horizon_days ** 0.5)
    monthly_low = max(0.0, monthly_total - monthly_spread)
    monthly_high = monthly_total + monthly_spread
    month_label = future_dates[0].strftime("%B %Y")
    notes = []
    if best == "seasonal_naive":
        notes.append("LightGBM did not beat the simple baseline on this data, "
                     "so the forecast uses the baseline.")
    if best == "arima":
        notes.append("ARIMA won the holdout, so the forecast uses ARIMA — "
                     "it beat LightGBM and the baseline on this data.")
    if best == "ets":
        notes.append("ETS won the holdout, so the forecast uses ETS — "
                     "it beat the other methods on this data.")
    if len(series) < 60:
        notes.append("Forecast is rough — history is short, so the range is wide.")
    # Every method's holdout score, so the app and the report can show all
    # three next to each other. Only methods that actually scored count.
    all_scores = {}
    for method, score in scores.items():
        if "mape" in score and score["mape"] is not None:
            all_scores[method] = {"mape": score["mape"], "mae": score["mae"]}
    return {
        "status": "ok", "label": label, "method": best,
        "all_scores": all_scores,
        "baseline_mape": baseline.get("mape"),
        "baseline_mae": baseline.get("mae"),
        "model_mape": chosen["mape"], "model_mae": chosen["mae"],
        "mape": chosen["mape"], "mae": chosen["mae"],
        "holdout_days": holdout_days,
        "holdout_from": str(series.index[-holdout_days].date()),
        "holdout_to": str(series.index[-1].date()),
        "train_days": int(len(series) - holdout_days),
        "forecast_days": pd.DataFrame(
            {"date": future_dates, "predicted": pred, "low": low, "high": high}),
        "monthly_total": monthly_total,
        "monthly_low": monthly_low,
        "monthly_high": monthly_high,
        "month_label": month_label,
        "notes": notes,
        "honesty_line": HONESTY_LINE,
        "rough": len(series) < 60,
        **info,
    }


def forecast_sales(clean, horizon_days=31):
    # Forecast total sales for next month, from the cleaned data.
    series, info = _daily_series(clean, "amount")
    if series is None:
        return {"status": "no_forecast",
                "reason": "No date found — no monthly trend, no forecast.",
                "honesty_line": HONESTY_LINE}
    big_days = _big_bill_days(clean)
    series, fix_notes = _fix_big_bill_days(series, big_days)
    result = forecast_series(series, horizon_days, label="sales")
    result["big_bill_days"] = [f"{d.date()}: one bill of {inr(b)} "
                               f"({b / t:.0%} of the day)"
                               for d, b, t in big_days]
    result["notes"] = fix_notes + result.get("notes", [])
    result["series_info"] = info
    return result


def forecast_product_units(clean, product, city, horizon_days=31):
    # Forecast one product in one city, in UNITS. Same method, same honesty.
    # Too little history means "not enough data", never a guess.
    part = clean[(clean["product"] == product) & (clean["city"] == city)]
    if len(part) == 0:
        return {"status": "no_data", "product": product, "city": city,
                "reason": f"{product} never sold in {city}."}
    series, info = _daily_series(part.assign(amount=part["quantity"]),
                                 "amount")
    if series is None or info["monthly_points"] < 3 or info["n_days"] < 30:
        return {"status": "not_enough_data", "product": product, "city": city,
                "reason": (f"Not enough data for this product "
                           f"({info.get('n_days', 0)} days, "
                           f"{info.get('monthly_points', 0)} months)."),
                "honesty_line": HONESTY_LINE}
    result = forecast_series(series, horizon_days,
                             label=f"{product} ({city})")
    result["product"] = product
    result["city"] = city
    result["order_qty"] = int(round(result["monthly_total"]))
    result["order_low"] = int(round(result["monthly_low"]))
    result["order_high"] = int(round(result["monthly_high"]))
    return result


def forecast_top_products(clean, analysis, per_city=5, horizon_days=31):
    # The top 5 products of each city, forecast in units. One line each:
    # how much to order next month, and how wrong the forecast was last time.
    jobs = []
    totals = analysis["product_totals"]
    for city in sorted(clean["city"].unique()):
        top = (totals.merge(clean[clean["city"] == city]
                            .groupby("product")["amount"].sum()
                            .rename("city_sales"),
                            left_on="product", right_index=True)
               .sort_values("city_sales", ascending=False).head(per_city))
        for product in top["product"]:
            jobs.append((product, city))
    # Each product forecast is independent — run them side by side.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(
            lambda job: forecast_product_units(clean, job[0], job[1],
                                               horizon_days), jobs))


# Run the forecast on a file from the command line.
if __name__ == "__main__":
    import sys
    from agents.cleaner import SafaiAgent
    from utils.file_reader import read_file

    path = sys.argv[1]
    data = read_file(path)
    clean = SafaiAgent().clean(data["main"])["cleaned"]
    result = forecast_sales(clean)
    if result["status"] != "ok":
        print(result["reason"])
        sys.exit(0)
    print(f"Method: {result['method']} (baseline MAPE "
          f"{result['baseline_mape']:.1f}%, model MAPE {result['model_mape']:.1f}%)")
    for method, score in result.get("all_scores", {}).items():
        print(f"  {method}: MAPE {score['mape']:.1f}%, "
              f"MAE {inr(score['mae'])} per day")
    print(f"Holdout: last {result['holdout_days']} days "
          f"({result['holdout_from']} to {result['holdout_to']})")
    print(f"MAPE {result['mape']:.1f}%, MAE {inr(result['mae'])} per day")
    print(f"{result['month_label']}: best guess {inr(result['monthly_total'])}, "
          f"likely range {inr(result['monthly_low'])}–{inr(result['monthly_high'])}")
    for note in result["notes"]:
        print(f"Note: {note}")
    print(result["honesty_line"])
