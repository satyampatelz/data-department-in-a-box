# ARIMA baseline: one more simple model to compare against.
# ARIMA(1,1,1) is fixed on purpose — this is a baseline, not a tuned model.
# It is scored on the same last-days holdout as the other forecasts,
# so the comparison with the seasonal-naive baseline is honest.
import os
import sys

# Let this file run on its own: python ml/arima_baseline.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from ml.forecast import HONESTY_LINE, _daily_series, _mape_mae

# Fixed order. 1 = one past value, 1 = one difference, 1 = one past error.
ARIMA_ORDER = (1, 1, 1)
# ARIMA needs a little history to fit. Less than this, no forecast.
MIN_DAYS = 30
# Same holdout as the main forecast: the most recent days only.
HOLDOUT_DAYS = 14


def _fit_arima(values, order=ARIMA_ORDER):
    # Fit ARIMA on past daily sales. statsmodels is imported here, so
    # the rest of the app still works even if statsmodels is missing.
    from statsmodels.tsa.arima.model import ARIMA

    model = ARIMA(values, order=order)
    return model.fit()


def _arima_predict(train_values, horizon):
    # Fit on the training days, predict the next days.
    fit = _fit_arima(train_values)
    return np.maximum(0.0, np.asarray(fit.forecast(horizon), dtype=float))


def arima_holdout_score(series, holdout_days=HOLDOUT_DAYS,
                        order=ARIMA_ORDER):
    # Score ARIMA on the most recent days only. Train on the past,
    # test on the last days. Same rule as the other forecasts.
    train = series.iloc[:-holdout_days]
    actual = series.iloc[-holdout_days:].values.astype(float)
    pred = _arima_predict(train.values, holdout_days)
    mape, mae = _mape_mae(actual, pred)
    return {"mape": mape, "mae": mae, "pred": pred, "actual": actual}


def compare_arima_baseline(series, holdout_days=HOLDOUT_DAYS,
                           order=ARIMA_ORDER):
    # ARIMA vs the seasonal-naive baseline, on the same holdout.
    # Returns both scores and the winner, in plain words.
    from ml.forecast import _seasonal_naive

    train = series.iloc[:-holdout_days]
    actual = series.iloc[-holdout_days:].values.astype(float)
    base_pred = _seasonal_naive(train, holdout_days)
    base_mape, base_mae = _mape_mae(actual, base_pred)
    try:
        arima = arima_holdout_score(series, holdout_days, order)
        arima_mape, arima_mae = arima["mape"], arima["mae"]
    except Exception as error:
        return {"status": "error", "reason": f"ARIMA failed: {error}",
                "baseline_mape": base_mape, "baseline_mae": base_mae,
                "winner": "seasonal_naive",
                "line": "ARIMA could not fit this data, so the baseline wins."}
    if arima_mape is not None and base_mape is not None \
            and arima_mape < base_mape:
        winner = "arima"
        line = (f"ARIMA beat the baseline on the holdout "
                f"(MAPE {arima_mape:.1f}% vs {base_mape:.1f}%).")
    else:
        winner = "seasonal_naive"
        line = (f"The simple baseline beat ARIMA on the holdout "
                f"(MAPE {base_mape:.1f}% vs {arima_mape:.1f}%). "
                f"Simple wins this time.")
    return {"status": "ok", "winner": winner, "line": line,
            "arima_mape": arima_mape, "arima_mae": arima_mae,
            "baseline_mape": base_mape, "baseline_mae": base_mae}


def arima_forecast(series, horizon_days=31, order=ARIMA_ORDER):
    # Forecast one daily series with ARIMA. Returns a dict: the forecast,
    # the range, and the honest holdout score. Same shape as forecast_series.
    n = len(series)
    info = {"n_days": int(n), "method": f"arima{order}",
            "honesty_line": HONESTY_LINE}
    if n < MIN_DAYS:
        return {"status": "not_enough_data",
                "reason": (f"Only {n} days of sales. "
                           "ARIMA needs at least 30 days, so no forecast."),
                **info}
    holdout_days = HOLDOUT_DAYS if n >= 60 else 7
    try:
        scored = arima_holdout_score(series, holdout_days, order)
    except Exception as error:
        return {"status": "error",
                "reason": f"ARIMA could not fit this data: {error}",
                **info}
    # The range comes from the spread of past errors on the holdout.
    # Daily band: prediction + p10/p90 of the daily residuals.
    # Monthly range: daily errors partly cancel over a month, so the
    # monthly error is the daily error times the square root of the days.
    residuals = scored["actual"] - scored["pred"]
    low_q, high_q = float(np.percentile(residuals, 10)), \
        float(np.percentile(residuals, 90))
    resid_std = float(np.std(residuals))
    try:
        pred = _arima_predict(series.values, horizon_days)
    except Exception as error:
        return {"status": "error",
                "reason": f"ARIMA could not forecast: {error}",
                **info}
    future_dates = pd.date_range(series.index[-1] + pd.Timedelta(days=1),
                                 periods=horizon_days, freq="D")
    low = np.maximum(0.0, pred + low_q)
    high = np.maximum(0.0, pred + high_q)
    monthly_total = float(pred.sum())
    monthly_spread = 1.28 * resid_std * (horizon_days ** 0.5)
    return {
        "status": "ok", "label": "sales",
        "mape": scored["mape"], "mae": scored["mae"],
        "holdout_days": holdout_days,
        "holdout_from": str(series.index[-holdout_days].date()),
        "holdout_to": str(series.index[-1].date()),
        "forecast_days": pd.DataFrame(
            {"date": future_dates, "predicted": pred, "low": low,
             "high": high}),
        "monthly_total": monthly_total,
        "monthly_low": max(0.0, monthly_total - monthly_spread),
        "monthly_high": monthly_total + monthly_spread,
        "month_label": future_dates[0].strftime("%B %Y"),
        **info,
    }


def arima_forecast_sales(clean, horizon_days=31, order=ARIMA_ORDER):
    # Forecast total sales for next month with ARIMA, from cleaned data.
    series, _info = _daily_series(clean, "amount")
    if series is None:
        return {"status": "no_forecast",
                "reason": "No date found — no monthly trend, no forecast.",
                "honesty_line": HONESTY_LINE}
    return arima_forecast(series, horizon_days, order)


# Run the ARIMA forecast on a file from the command line.
if __name__ == "__main__":
    import sys
    from agents.cleaner import SafaiAgent
    from agents.analyst import inr
    from utils.file_reader import read_file

    path = sys.argv[1]
    data = read_file(path)
    clean = SafaiAgent().clean(data["main"])["cleaned"]
    result = arima_forecast_sales(clean)
    if result["status"] != "ok":
        print(result["reason"])
        sys.exit(0)
    print(f"Method: {result['method']} "
          f"(holdout MAPE {result['mape']:.1f}%, "
          f"MAE {inr(result['mae'])} per day)")
    print(f"Holdout: last {result['holdout_days']} days "
          f"({result['holdout_from']} to {result['holdout_to']})")
    print(f"{result['month_label']}: best guess {inr(result['monthly_total'])}, "
          f"likely range {inr(result['monthly_low'])}–{inr(result['monthly_high'])}")
    print(result["honesty_line"])
