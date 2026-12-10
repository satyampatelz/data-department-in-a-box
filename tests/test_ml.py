# Tests for the ML piece (forecast, anomaly, basket).
# Run: python tests/test_ml.py
# No extra library needed, plain Python only.
import datetime
import os
import sys

# Project root is one folder above this file.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import pandas as pd

from agents.analyst import HisaabAgent
from agents.cleaner import SafaiAgent
from ml.anomaly import detect_anomalies
from ml.arima_baseline import (arima_forecast, arima_forecast_sales,
                               compare_arima_baseline)
from ml.basket import basket_analysis
from ml.forecast import (HONESTY_LINE, forecast_product_units,
                         forecast_sales, forecast_series,
                         forecast_top_products)
from utils.file_reader import read_file

DEMO = os.path.join(BASE, "data", "demo_shop_sales.xlsx")

_CACHE = {}


def load_demo():
    # Read the demo file, clean it with Safai. Done once, every test uses it.
    if "demo" not in _CACHE:
        data = read_file(DEMO)
        clean = SafaiAgent().clean(data["main"])["cleaned"]
        stock = None
        for name, sheet in data["sheets"].items():
            if "stock" in name.lower():
                stock = sheet
        _CACHE["demo"] = (clean, stock)
    return _CACHE["demo"]


def _small_frame(days=20, start=datetime.date(2026, 11, 1), amount=500.0):
    # A tiny shop file: one product, one city, a few days of steady sales.
    rows = []
    for i in range(days):
        day = start + datetime.timedelta(days=i)
        rows.append({"date": pd.Timestamp(day), "product": "Atta 10kg",
                     "city": "Patna", "amount": amount, "quantity": 1,
                     "bill_no": f"B{i + 1}"})
    return pd.DataFrame(rows)


def test_forecast_holdout_and_rupee_scores():
    # (a) The forecast is tested on the most recent days only (time-based
    # holdout, never a random split), and the error is reported in rupees.
    clean, _ = load_demo()
    result = forecast_sales(clean)
    assert result["status"] == "ok", f"forecast failed: {result}"
    # The holdout is the last 14 days, ending on the last day of the data.
    assert result["holdout_days"] == 14, result["holdout_days"]
    assert result["holdout_to"] == "2026-11-30", result["holdout_to"]
    assert result["holdout_from"] == "2026-11-17", result["holdout_from"]
    # MAPE in % and MAE in rupees, both on the holdout.
    assert result["mape"] is not None and result["mape"] > 0, result["mape"]
    assert result["mae"] is not None and result["mae"] > 0, result["mae"]
    # The honest line is in every forecast output.
    assert result["honesty_line"] == HONESTY_LINE


def test_baseline_always_shown_and_used_when_better():
    # (b) The seasonal-naive baseline is always shown next to the model.
    clean, _ = load_demo()
    result = forecast_sales(clean)
    assert result["baseline_mape"] is not None, "baseline MAPE missing"
    assert result["baseline_mae"] is not None, "baseline MAE missing"
    assert result["model_mape"] is not None, "model MAPE missing"
    # On the demo the model beats the baseline, so the model is used.
    assert result["model_mape"] < result["baseline_mape"], result
    # A perfectly weekly series: the baseline cannot be beaten, so the
    # forecast must USE the baseline and say so.
    week = [100.0, 200.0, 300.0, 400.0, 500.0, 600.0, 700.0]
    values = [week[i % 7] for i in range(90)]
    dates = pd.date_range("2026-09-01", periods=90, freq="D")
    series = pd.Series(values, index=dates)
    plain = forecast_series(series)
    assert plain["status"] == "ok", plain
    assert plain["method"] == "seasonal_naive", plain["method"]
    assert plain["model_mape"] == plain["baseline_mape"], plain
    assert any("baseline" in note for note in plain["notes"]), plain["notes"]


def test_too_short_history_no_forecast():
    # (c) Too little history means no forecast, said in plain words.
    # Never a guessed number.
    frame = _small_frame(days=20)
    result = forecast_sales(frame)
    assert result["status"] == "no_forecast", result
    assert "too short" in result["reason"].lower(), result["reason"]
    # Same for one product: not enough data, never a guess.
    one = forecast_product_units(frame, "Atta 10kg", "Patna")
    assert one["status"] == "not_enough_data", one
    assert "not enough data" in one["reason"].lower(), one["reason"]


def test_stockout_caught():
    # (d) The planted stock-out: Sugar 1kg Patna stops selling after
    # mid-November, and the Stock sheet says stock is 0. The detector must
    # catch it and say the stock is finished, with the action "Order stock".
    clean, stock = load_demo()
    found = detect_anomalies(clean, stock)
    sugar = [a for a in found if a["product"] == "Sugar 1kg"
             and a["city"] == "Patna" and a["source"] == "zero-run"]
    assert len(sugar) >= 1, f"sugar stock-out not found: {found}"
    hit = sugar[0]
    assert "stock finished" in hit["cause"].lower(), hit["cause"]
    assert hit["action"] == "Order stock", hit["action"]


def test_diwali_jump_is_festival_not_problem():
    # (e) The Diwali mustard-oil jump: 3x sales for 3 days around Diwali.
    # It must be found, and NOT called a problem — "festival, ignore".
    # The demo file has no such jump, so this runs on synthetic data.
    rows = []
    day = datetime.date(2026, 9, 1)
    for i in range(71):
        # Steady sales with a little wobble, so the jump stands out.
        amount = 3000.0 + (i % 5) * 100.0
        if day in (datetime.date(2026, 11, 6), datetime.date(2026, 11, 7),
                   datetime.date(2026, 11, 8)):
            amount = 9000.0  # Diwali week: 3x the normal day.
        rows.append({"date": pd.Timestamp(day), "product": "Mustard Oil 1l",
                     "city": "Patna", "amount": amount, "quantity": 30,
                     "bill_no": f"D{i + 1}"})
        day += datetime.timedelta(days=1)
    frame = pd.DataFrame(rows)
    stock = pd.DataFrame([{"product": "Mustard Oil 1l", "city": "Patna",
                           "stock_qty": 50}])
    found = detect_anomalies(frame, stock)
    diwali = [a for a in found if a["product"] == "Mustard Oil 1l"
              and str(a["date"].date()) in ("2026-11-06", "2026-11-07",
                                            "2026-11-08")]
    assert len(diwali) >= 1, f"Diwali jump not found: {found}"
    for hit in diwali:
        assert "festival" in hit["cause"].lower(), hit["cause"]
        assert hit["action"] == "Ignore — festival", hit["action"]


def test_bulk_bill_noted():
    # (f) The single Rs 45,000 bulk bill on 20 Sep is noted as one big bill,
    # not a trend. It must not bend the forecast or be called a sales jump.
    clean, stock = load_demo()
    found = detect_anomalies(clean, stock)
    bulk = [a for a in found
            if str(a["date"].date()) == "2026-09-20"
            and "one big bill" in a["cause"].lower()]
    assert len(bulk) >= 1, f"bulk bill not found: {found}"
    assert "45,000" in bulk[0]["cause"], bulk[0]["cause"]
    assert bulk[0]["action"] == "Ignore — one big bill", bulk[0]["action"]


def test_basket_finds_real_pairs():
    # (g) The basket finds at least 2 real pairs, with counts.
    # A pair that appeared twice is not a pattern — every pair here is in
    # 10 or more bills.
    clean, _ = load_demo()
    pairs = basket_analysis(clean)
    assert len(pairs) >= 2, f"expected 2+ pairs, got {pairs}"
    for pair in pairs:
        assert pair["bills"] >= 10, pair
        assert pair["confidence_pct"] > 0, pair
    by_pair = {tuple(sorted([p["a"], p["b"]])): p["bills"] for p in pairs}
    assert by_pair.get(("Atta 10kg", "Rice 1kg")) == 11, by_pair
    assert by_pair.get(("Biscuits 200g", "Sugar 1kg")) == 11, by_pair


def test_forecast_is_a_range():
    # (h) The forecast is a range, never a single magic number.
    clean, _ = load_demo()
    result = forecast_sales(clean)
    assert result["monthly_low"] < result["monthly_total"], result
    assert result["monthly_total"] < result["monthly_high"], result
    # The daily chart data also carries a band, not one line.
    days = result["forecast_days"]
    assert "low" in days.columns and "high" in days.columns, days.columns
    assert (days["low"] <= days["high"]).all(), days
    # Product forecasts are ranges too.
    analysis = HisaabAgent().analyse(clean)
    top = forecast_top_products(clean, analysis)
    ok = [r for r in top if r["status"] == "ok"]
    assert len(ok) >= 5, f"expected 5+ product forecasts, got {len(ok)}"
    for row in ok:
        assert row["order_low"] < row["order_high"], row


def test_arima_forecast_is_a_range_and_compared():
    # (i) ARIMA baseline: forecasts 31 days as a range (never one magic
    # number), with a real holdout MAPE/MAE in rupees. The comparison with
    # the seasonal-naive baseline names the true winner — whichever MAPE
    # is lower — in plain words.
    clean, _ = load_demo()
    result = arima_forecast_sales(clean)
    assert result["status"] == "ok", f"arima failed: {result}"
    assert result["method"] == "arima(1, 1, 1)", result["method"]
    assert result["mape"] is not None and result["mape"] > 0, result["mape"]
    assert result["mae"] is not None and result["mae"] > 0, result["mae"]
    assert len(result["forecast_days"]) == 31, result["forecast_days"]
    assert result["monthly_low"] < result["monthly_total"], result
    assert result["monthly_total"] < result["monthly_high"], result
    assert result["honesty_line"] == HONESTY_LINE
    # Comparison: the winner is the method with the lower holdout MAPE.
    from ml.forecast import _daily_series
    series, _ = _daily_series(clean, "amount")
    compared = compare_arima_baseline(series)
    assert compared["status"] == "ok", compared
    assert compared["arima_mape"] is not None, compared
    assert compared["baseline_mape"] is not None, compared
    if compared["arima_mape"] < compared["baseline_mape"]:
        assert compared["winner"] == "arima", compared
    else:
        assert compared["winner"] == "seasonal_naive", compared
    assert "MAPE" in compared["line"], compared["line"]


def test_arima_short_history_no_forecast():
    # (j) Too little history means no ARIMA forecast, said in plain words.
    # Never a guessed number.
    frame = _small_frame(days=20)
    result = arima_forecast_sales(frame)
    assert result["status"] == "not_enough_data", result
    assert "30 days" in result["reason"], result["reason"]


def test_price_experiment_mustard_oil():
    # (k) Price experiment #1: mustard oil +10% (Rs 180 -> Rs 198) from
    # 1 Oct. Before vs after, festival days left out, cooking oil (no price
    # change) as the control. The numbers below are the real demo numbers.
    from ml.price_experiment import price_change_effect
    clean, _ = load_demo()
    result = price_change_effect(clean)
    assert result["status"] == "ok", f"price experiment failed: {result}"
    assert result["price_before"] == 180.0, result["price_before"]
    assert result["price_after"] == 198.0, result["price_after"]
    before, after = result["table"]
    # Before: 61 days (Aug-Sep, no festivals). After: 43 days (Oct-Nov
    # minus 18 festival days: Durga Puja 5, Diwali 5, Chhath 8).
    assert before["days"] == 61, before
    assert after["days"] == 43, after
    assert before["units_per_day"] == 0.59, before
    assert after["units_per_day"] == 0.58, after
    assert before["revenue_per_day"] == 106.23, before
    assert after["revenue_per_day"] == 115.12, after
    # Units almost flat, revenue up a little — the price rise did not cut
    # units, but the control (cooking oil) rose 32%, so the line must say
    # the price rise may have held mustard oil back, not "season".
    assert result["control"] is not None, result
    assert result["control"]["units_change_pct"] > 0, result["control"]
    assert "held it back" in result["line"], result["line"]
    assert "hint, not proof" in result["line"], result["line"]


def test_price_experiment_sugar_placebo():
    # (l2) Price experiment #2 (placebo): Sugar 1kg had NO price change
    # (Rs 45 before and after 1 Oct), so the method must report a flat
    # price and must NOT blame the price for the units fall. Real demo
    # numbers: units/day 1.23 -> 0.70 (-43%), control Rice 1kg +56%.
    from ml.price_experiment import price_change_effect_2
    clean, _ = load_demo()
    result = price_change_effect_2(clean)
    assert result["status"] == "ok", f"placebo failed: {result}"
    assert result["price_before"] == 45.0, result["price_before"]
    assert result["price_after"] == 45.0, result["price_after"]
    before, after = result["table"]
    assert before["units_per_day"] == 1.23, before
    assert after["units_per_day"] == 0.70, after
    assert result["control"]["units_change_pct"] > 0, result["control"]
    assert "held it back" not in result["line"], result["line"]
    assert "price did not cause this fall" in result["line"], result["line"]


def test_price_experiment_synthetic_numbers():
    # (l) The same maths on a tiny frame with known numbers: 10 days at
    # 2 units/day for Rs 100, then 10 days at 1 unit/day for Rs 110.
    # Units/day must fall exactly 50%, revenue/day exactly 45%.
    from ml.price_experiment import price_change_effect
    rows = []
    day = datetime.date(2026, 1, 5)
    for i in range(20):
        # First 10 days: price 100, 2 units a day. Next 10: price 110, 1 unit.
        price, qty = (100, 2) if i < 10 else (110, 1)
        rows.append({"date": pd.Timestamp(day), "product": "Mustard Oil 1l",
                     "city": "Patna", "amount": price * qty, "quantity": qty,
                     "bill_no": f"P{i + 1}"})
        day += datetime.timedelta(days=1)
    frame = pd.DataFrame(rows)
    result = price_change_effect(
        frame, change_date=datetime.date(2026, 1, 15),
        control=None, start=datetime.date(2026, 1, 5),
        end=datetime.date(2026, 1, 24))
    assert result["status"] == "ok", result
    assert result["price_before"] == 100.0, result
    assert result["price_after"] == 110.0, result
    assert result["units_change_pct"] == -50.0, result
    assert result["revenue_change_pct"] == -45.0, result
    assert result["control"] is None, result


def test_break_even_synthetic_numbers():
    # (m) Break-even on known numbers: Rs 1,000 fixed cost, Rs 100 per
    # report, Rs 0 per report. 10 reports exactly cover it, 20 make Rs 1,000.
    from ml.break_even import break_even
    result = break_even(fixed_cost=1000.0, price_per_report=100.0,
                        variable_cost=0.0)
    assert result["status"] == "ok", result
    assert result["reports_needed"] == 10, result
    assert result["shops_needed"] == 10, result
    by_count = {r["reports_per_month"]: r for r in result["table"]}
    assert by_count[10]["profit"] == 0.0, by_count
    assert by_count[20]["profit"] == 1000.0, by_count
    assert by_count[5]["status"] == "loss", by_count
    # Price below the per-report cost: no number of reports ever breaks even.
    never = break_even(fixed_cost=1000.0, price_per_report=50.0,
                       variable_cost=80.0)
    assert never["status"] == "never", never


def test_break_even_demo_defaults():
    # (n) Demo prices: Rs 99 per report, Rs 500 fixed cost a month, Rs 0
    # per report. 500 / 99 = 5.05, so 6 reports a month break even.
    from ml.break_even import break_even
    result = break_even()
    assert result["status"] == "ok", result
    assert result["reports_needed"] == 6, result
    assert result["shops_needed"] == 6, result
    by_count = {r["reports_per_month"]: r for r in result["table"]}
    assert by_count[10]["profit"] == 490.0, by_count
    assert "6 reports a month" in result["line"], result["line"]


def test_festival_lookup_accepts_text_dates():
    # Forecast code may pass a Timestamp, date or ISO text.
    from utils.festivals import festival_name, is_festival
    assert festival_name("2026-11-08") == "Diwali"
    assert is_festival("2026-11-09")
    assert festival_name("not a date") is None

def test_basket_ignores_blank_bills():
    # Blank bill numbers must not create a fake bought-together pair.
    rows = []
    for _ in range(12):
        rows.append({"bill_no": "", "product": "Rice 1kg", "amount": 100})
        rows.append({"bill_no": "", "product": "Atta 10kg", "amount": 300})
    assert basket_analysis(pd.DataFrame(rows), min_bills=2) == []
    assert basket_analysis(pd.DataFrame([{"bill_no": "B1"}])) == []

def test_break_even_rejects_bad_inputs():
    # Negative or infinite money inputs cannot give a useful answer.
    from ml.break_even import break_even
    assert break_even(fixed_cost=-1)["status"] == "invalid"
    assert break_even(price_per_report=float("inf"))["status"] == "invalid"
    zero = break_even(fixed_cost=0, price_per_report=99, variable_cost=0)
    assert zero["reports_needed"] == 0, zero
    assert "0 shops" in zero["line"], zero["line"]

def test_forecast_sheet_in_workbook():
    # The workbook's 4th sheet, Forecast, shows the prediction + range +
    # holdout MAPE/MAE, and the product order quantities.
    import io
    from openpyxl import load_workbook
    from agents.reporter import BataoAgent
    data = read_file(DEMO)
    clean_result = SafaiAgent().clean(data["main"])
    clean = clean_result["cleaned"]
    stock = None
    for name, sheet in data["sheets"].items():
        if "stock" in name.lower():
            stock = sheet
    analysis = HisaabAgent().analyse(clean, stock)
    forecast = forecast_sales(clean)
    top = forecast_top_products(clean, analysis)
    raw = BataoAgent(use_llm=False).build_workbook(
        clean_result, analysis, None, forecast, top)
    wb = load_workbook(io.BytesIO(raw))
    assert wb.sheetnames == ["Clean Data", "Dashboard", "Audit Log",
                             "Forecast"], wb.sheetnames
    sheet = wb["Forecast"]
    # Best guess and range, in rupees, next to the method and the holdout score.
    assert sheet["B3"].value == round(forecast["monthly_total"]), sheet["B3"].value
    assert sheet["B4"].value == round(forecast["monthly_low"]), sheet["B4"].value
    assert sheet["B5"].value == round(forecast["monthly_high"]), sheet["B5"].value
    assert sheet["B7"].value == forecast["method"], sheet["B7"].value
    assert sheet["B9"].value == f"{forecast['mape']:.1f}%", sheet["B9"].value
    # A product row: Wheat Flour 5kg Patna, order 13 units (range 9–17,
    # holdout MAPE 27% — ARIMA now competes at product level too, so the
    # range and MAPE moved from the old 9–16 / 39.1%).
    rows = list(sheet.iter_rows(values_only=True))
    wheat = [r for r in rows if r[0] == "Wheat Flour 5kg" and r[1] == "Patna"]
    assert len(wheat) == 1, wheat
    assert wheat[0][2] == 13 and wheat[0][3] == 9 and wheat[0][4] == 17, wheat[0]
    assert wheat[0][5] == "27%", wheat[0]
    # The honest line is on the sheet.
    texts = [str(r[0]) for r in rows if r[0]]
    assert any(HONESTY_LINE in t for t in texts), texts


def test_arima_is_in_the_forecast_and_wins_on_demo():
    # ARIMA is now a candidate inside the real forecast, not a side file.
    # The winner is picked by holdout MAPE, and all three scores are shown.
    clean, _ = load_demo()
    result = forecast_sales(clean)
    assert result["status"] == "ok", result
    scores = result.get("all_scores", {})
    assert "arima" in scores, f"ARIMA missing from scores: {scores}"
    assert "lightgbm" in scores, f"LightGBM missing from scores: {scores}"
    assert "seasonal_naive" in scores, f"baseline missing: {scores}"
    # On the demo file ARIMA beats LightGBM and the baseline on the holdout,
    # so the December forecast must use ARIMA.
    assert scores["arima"]["mape"] < scores["lightgbm"]["mape"], scores
    assert scores["arima"]["mape"] < scores["seasonal_naive"]["mape"], scores
    assert result["method"] == "arima", result["method"]
    assert result["mape"] == scores["arima"]["mape"], result
    assert result["monthly_total"] > 0, result["monthly_total"]
    assert result["monthly_low"] < result["monthly_total"] \
        < result["monthly_high"], result


def test_ets_competes_from_60_days():
    # ETS used to need 180+ days, so it never ran on the demo file
    # (122 days). Now it runs from 60 days. It does NOT win on demo —
    # ARIMA (49.5%) still beats it — and the test says so honestly.
    clean, _ = load_demo()
    result = forecast_sales(clean)
    assert result["status"] == "ok", result
    scores = result.get("all_scores", {})
    assert "ets" in scores, f"ETS missing from scores: {scores}"
    assert scores["ets"]["mape"] > scores["arima"]["mape"], scores
    assert scores["ets"]["mape"] < scores["lightgbm"]["mape"], scores
    assert result["method"] == "arima", result["method"]


def test_forecast_sheet_lists_all_methods():
    # The Forecast sheet in the workbook lists every method's holdout MAPE.
    from agents.analyst import HisaabAgent
    from agents.reporter import BataoAgent

    clean, stock = load_demo()
    analysis = HisaabAgent().analyse(clean, stock)
    forecast = forecast_sales(clean)
    assert forecast["status"] == "ok", forecast
    workbook = BataoAgent(use_llm=False).build_workbook(
        {"cleaned": clean, "audit": [], "profile": {}},
        analysis, None, forecast, [])
    from openpyxl import load_workbook
    import io
    wb = load_workbook(io.BytesIO(workbook))
    sheet = wb["Forecast"]
    texts = [str(c.value) for row in sheet.iter_rows() for c in row
             if c.value is not None]
    assert any("arima" in t for t in texts), texts
    assert any("lightgbm" in t for t in texts), texts
    assert any("seasonal_naive" in t for t in texts), texts


if __name__ == "__main__":
    tests = [test_forecast_holdout_and_rupee_scores,
             test_baseline_always_shown_and_used_when_better,
             test_too_short_history_no_forecast,
             test_stockout_caught,
             test_diwali_jump_is_festival_not_problem,
             test_bulk_bill_noted,
             test_basket_finds_real_pairs,
             test_forecast_is_a_range,
             test_arima_forecast_is_a_range_and_compared,
             test_arima_short_history_no_forecast,
             test_price_experiment_mustard_oil,
             test_price_experiment_sugar_placebo,
             test_price_experiment_synthetic_numbers,
             test_break_even_synthetic_numbers,
             test_break_even_demo_defaults,
             test_festival_lookup_accepts_text_dates,
             test_basket_ignores_blank_bills,
             test_break_even_rejects_bad_inputs,
             test_forecast_sheet_in_workbook,
             test_arima_is_in_the_forecast_and_wins_on_demo,
             test_ets_competes_from_60_days,
             test_forecast_sheet_lists_all_methods]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"PASS: {test.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL: {test.__name__} — {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} tests passed.")
    sys.exit(1 if failed else 0)
