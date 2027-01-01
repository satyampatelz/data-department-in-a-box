# Tests for the Hisaab Agent. Run: python tests/test_analyst.py
# No extra library needed, plain Python only.
import datetime
import os
import sys

# Project root is one folder above this file.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from agents.analyst import HisaabAgent, _clean_stock, inr
from agents.cleaner import SafaiAgent
from utils.file_reader import read_file

DEMO = os.path.join(BASE, "data", "demo_shop_sales.xlsx")
# The cleaned total, verified by the Safai run (479 in, 458 out).
EXPECTED_GRAND_TOTAL = 251824.0
EXPECTED_PROFIT = 37138.0
EXPECTED_DEAD_RUPEES = 8681.0

_CACHE = {}


def load_analysis():
    # Read the demo file, clean it with Safai, analyse it with Hisaab.
    # Done once, every test uses the same result.
    if "result" not in _CACHE:
        data = read_file(DEMO)
        clean = SafaiAgent().clean(data["main"])["cleaned"]
        stock = None
        for name, sheet in data["sheets"].items():
            if "stock" in name.lower():
                stock = sheet
        _CACHE["result"] = HisaabAgent().analyse(clean, stock)
    return _CACHE["result"]


def test_grand_total():
    # The cleaned total must be Rs 2,51,824. Exact, never approximate.
    result = load_analysis()
    assert result["grand_total"] == EXPECTED_GRAND_TOTAL, \
        f"grand total {result['grand_total']}, expected {EXPECTED_GRAND_TOTAL}"


def test_cross_checks():
    # The parts must add up to the whole: city, product, monthly.
    result = load_analysis()
    checks = result["checks"]
    assert checks["city_sum_ok"], "city totals do not add up to the grand total"
    assert checks["product_sum_ok"], "product totals do not add up to the grand total"
    assert checks["monthly_sum_ok"], "monthly totals do not add up to the grand total"
    # City sums, checked by hand too.
    assert abs(result["city_totals"]["sales"].sum()
               - result["grand_total"]) <= 1, "city sum is off"
    assert abs(result["product_totals"]["sales"].sum()
               - result["grand_total"]) <= 1, "product sum is off"


def test_abc():
    # A-products give about 80% of the profit. A + B + C must be 100%.
    result = load_analysis()
    groups = {g["group"]: g for g in result["abc_groups"]}
    assert "A" in groups and groups["A"]["products"] > 0, "no A-products found"
    assert 70 <= groups["A"]["profit_share"] <= 85, \
        f"A share {groups['A']['profit_share']:.1f}%, expected about 80%"
    total_share = sum(g["profit_share"] for g in result["abc_groups"])
    assert abs(total_share - 100) <= 0.1, f"ABC shares add to {total_share}%"
    # A-products are the top products by profit, in order.
    table = result["abc_table"]
    a_products = table[table["group"] == "A"]["product"].tolist()
    assert a_products[0] == "Atta 10kg", f"top profit product is {a_products[0]}"


def test_margin():
    # Total profit Rs 37,138, margin about 14.7%. City profits add up too.
    result = load_analysis()
    assert result["total_profit"] == EXPECTED_PROFIT, \
        f"profit {result['total_profit']}, expected {EXPECTED_PROFIT}"
    assert 14 <= result["margin_pct"] <= 16, \
        f"margin {result['margin_pct']:.1f}%, expected about 14.7%"
    city_profit = result["margin_by_city"]["profit"].sum()
    assert abs(city_profit - result["total_profit"]) <= 1, \
        "city profits do not add up to total profit"


def test_dead_stock():
    # Rs 8,681 is stuck: Besan in Muzaffarpur, Matchbox in Gaya. Listed by product.
    result = load_analysis()
    assert result["dead_stock_rupees"] == EXPECTED_DEAD_RUPEES, \
        f"dead stock Rs {result['dead_stock_rupees']}, expected {EXPECTED_DEAD_RUPEES}"
    dead = result["dead_stock"]
    pairs = {(r["product"], r["city"]) for _, r in dead.iterrows()}
    assert ("Besan 1kg", "Muzaffarpur") in pairs, "Besan dead stock missing"
    assert ("Matchbox", "Gaya") in pairs, "Matchbox dead stock missing"
    assert (dead["rupees_stuck"] > 0).all(), "a dead row has no rupees stuck"


def test_reorder():
    # At least one "order now" line: Sugar in Patna, stock is 0.
    result = load_analysis()
    reorder = result["reorder"]
    urgent = reorder[reorder["status"] == "order now"]
    assert len(urgent) >= 1, "no 'order now' line in the reorder list"
    sugar = urgent[(urgent["product"] == "Sugar 1kg")
                   & (urgent["city"] == "Patna")]
    assert len(sugar) == 1, "Sugar in Patna is not flagged order now"
    assert sugar.iloc[0]["stock_qty"] == 0, "Sugar Patna stock is not 0"
    assert sugar.iloc[0]["days_left"] == 0, "Sugar Patna days left is not 0"
    assert sugar.iloc[0]["order_qty"] > 0, "no order quantity for Sugar Patna"


def test_no_percentage_without_count():
    # Every percentage must sit next to its raw count. Every decision ends in rupees.
    result = load_analysis()
    table = result["abc_table"]
    # The ABC table has bills and units next to every profit share.
    assert "bills" in table.columns and "units" in table.columns, \
        "ABC table has no raw counts next to the percentages"
    assert (table["bills"] > 0).all(), "a product has 0 bills in the ABC table"
    # Every decision line ends in a rupee value.
    assert len(result["decision_lines"]) <= 3, "more than 3 decision lines"
    for line in result["decision_lines"]:
        assert "₹" in line, f"decision line has no rupee value: {line}"


def test_segmentation():
    # Rules are the truth: Atta is fast, Matchbox is slow, nothing is dead.
    result = load_analysis()
    table = result["segmentation"]
    rules = dict(zip(table["product"], table["rule"]))
    assert rules["Atta 10kg"] == "fast", "Atta is not fast"
    assert rules["Matchbox"] == "slow", "Matchbox is not slow"
    assert "dead" not in set(rules.values()), "a product is called dead, none is"
    # K-Means is only a label. Its agreement is a number between 0 and 1.
    assert 0 <= result["kmeans_agreement"] <= 1, "bad K-Means agreement value"
    assert result["kmeans_agreement"] >= 0.5, \
        f"K-Means agrees on only {result['kmeans_agreement']:.0%}"


def test_inr_missing_values_stay_missing():
    # A missing rupee value must not be printed as a real zero.
    assert inr(None) == "₹—"
    assert inr(float("nan")) == "₹—"
    assert inr(float("inf")) == "₹—"
    assert inr(-123456) == "₹-1,23,456"

def test_segmentation_with_two_products():
    # K-Means must not ask for three clusters from only two products.
    import datetime
    import pandas as pd
    clean = pd.DataFrame([
        [datetime.date(2026, 8, 1), "Rice 1kg", "Patna", 2, 50, 100, 40, "B1"],
        [datetime.date(2026, 8, 2), "Sugar 1kg", "Patna", 1, 45, 45, 35, "B2"],
    ], columns=["date", "product", "city", "quantity", "unit_price",
                "amount", "cost_price", "bill_no"])
    result = HisaabAgent().analyse(clean)
    assert len(result["segmentation"]) == 2, result["segmentation"]
    assert 0 <= result["kmeans_agreement"] <= 1

def test_abc_when_shop_makes_no_profit():
    # Loss-making data has no A-products and no invented profit share.
    import datetime
    import pandas as pd
    clean = pd.DataFrame([
        [datetime.date(2026, 8, 1), "Rice 1kg", "Patna", 2, 40, 80, 50, "B1"],
        [datetime.date(2026, 8, 2), "Sugar 1kg", "Patna", 1, 30, 30, 35, "B2"],
    ], columns=["date", "product", "city", "quantity", "unit_price",
                "amount", "cost_price", "bill_no"])
    result = HisaabAgent().analyse(clean)
    assert result["total_profit"] < 0, result["total_profit"]
    assert result["abc_groups"][0]["products"] == 0, result["abc_groups"]
    assert all(g["profit_share"] == 0 for g in result["abc_groups"])
    assert not any("0 products" in line for line in result["decision_lines"])

def test_stock_missing_is_not_zero_and_duplicates_add():
    # Blank stock is unknown; two known stock rows for one shelf add up.
    import pandas as pd
    stock = pd.DataFrame([
        ["Rice 1kg", "Patna", ""],
        ["Sugar 1kg", "Patna", "4"],
        ["Sugar 1kg", "Patna", "6"],
    ], columns=["Product", "City", "Stock Qty"])
    clean = _clean_stock(stock)
    by_product = dict(zip(clean["product"], clean["stock_qty"]))
    assert pd.isna(by_product["Rice 1kg"]), by_product
    assert by_product["Sugar 1kg"] == 10, by_product

def test_abc_crossing_product_is_a_and_loss_is_c():
    # A reaches 80%: the crossing product belongs to A, loss product to C.
    import pandas as pd
    clean = pd.DataFrame([
        [datetime.date(2026, 8, 1), "Big", "Patna", 1, 170, 170, 100, "B1"],
        [datetime.date(2026, 8, 1), "Cross", "Patna", 1, 120, 120, 100, "B2"],
        [datetime.date(2026, 8, 1), "Small", "Patna", 1, 110, 110, 100, "B3"],
        [datetime.date(2026, 8, 1), "Loss", "Patna", 1, 90, 90, 100, "B4"],
    ], columns=["date", "product", "city", "quantity", "unit_price",
                "amount", "cost_price", "bill_no"])
    result = HisaabAgent().analyse(clean)
    groups = dict(zip(result["abc_table"]["product"],
                      result["abc_table"]["group"]))
    assert groups["Big"] == "A" and groups["Cross"] == "A", groups
    assert groups["Loss"] == "C", groups
    assert result["insights"]["loss_products"][0]["product"] == "Loss"

def test_margin_uses_cost_known_sales_and_reports_coverage():
    # One row has no cost: margin must not divide by its sales.
    import pandas as pd
    clean = pd.DataFrame([
        [datetime.date(2026, 8, 1), "Rice", "Patna", 1, 100, 100, 80, "B1"],
        [datetime.date(2026, 8, 2), "Dal", "Patna", 1, 100, 100, None, "B2"],
    ], columns=["date", "product", "city", "quantity", "unit_price",
                "amount", "cost_price", "bill_no"])
    result = HisaabAgent().analyse(clean)
    assert result["total_profit"] == 20, result["total_profit"]
    assert abs(result["margin_pct"] - 20) < 0.01, result["margin_pct"]
    assert abs(result["profit_coverage_pct"] - 50) < 0.01

def test_insights_trend_and_avg_bill():
    import pandas as pd
    clean = pd.DataFrame([
        [datetime.date(2026, 7, 1), "Rice", "Patna", 1, 100, 100, 80, "B1"],
        [datetime.date(2026, 8, 1), "Rice", "Patna", 1, 150, 150, 80, "B2"],
    ], columns=["date", "product", "city", "quantity", "unit_price",
                "amount", "cost_price", "bill_no"])
    insights = HisaabAgent().analyse(clean)["insights"]
    assert insights["bills"] == 2 and insights["avg_bill"] == 125
    assert abs(insights["trend_pct"] - 50) < 0.01, insights

if __name__ == "__main__":
    tests = [test_grand_total, test_cross_checks, test_abc, test_margin,
             test_dead_stock, test_reorder, test_no_percentage_without_count,
             test_segmentation,
             test_inr_missing_values_stay_missing,
             test_segmentation_with_two_products,
             test_abc_when_shop_makes_no_profit,
             test_stock_missing_is_not_zero_and_duplicates_add,
             test_abc_crossing_product_is_a_and_loss_is_c,
             test_margin_uses_cost_known_sales_and_reports_coverage,
             test_insights_trend_and_avg_bill]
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
