# Tests: messy real-world files must not crash and must stay honest.
import csv
import os
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from agents.analyst import HisaabAgent
from agents.checker import SawaalAgent
from agents.cleaner import SafaiAgent
from agents.reporter import BataoAgent
from utils.file_reader import read_file


def run_rows(rows):
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                     newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
        path = f.name
    data = read_file(path)
    cr = SafaiAgent().clean(data["main"])
    analysis = HisaabAgent().analyse(cr["cleaned"], None)
    check = SawaalAgent().verify(analysis, cr, path)
    return cr, analysis, check


def test_hindi_headers_and_returns():
    rows = [["Tareekh", "Saman", "Sheher", "Matra", "Rakam", "Lagat"],
            ["01/11/2026", "Cheeni 1kg", "पटना", 2, 90, 38],
            ["02/11/2026", "Cheeni 1kg", "Patna", -1, -45, 38],
            ["03/11/2026", "Aata 10kg", "Gaya", 1, 420, 360]]
    _cr, a, check = run_rows(rows)
    assert a["grand_total"] == 465, a["grand_total"]
    assert a["insights"]["returns_rupees"] == 45
    assert a["insights"]["gross_sales"] == 510
    assert check["verified"], check["failure_notes"]
    assert len(check["checks"]) == 10


def test_no_bill_number_no_crash():
    rows = [["date", "product", "city", "amount", "quantity", "cost_price"],
            ["2026-11-01", "Rice", "Patna", 500, 5, 80]]
    _cr, a, check = run_rows(rows)
    assert a["total_profit"] == 100
    assert a["insights"]["bills"] == 0 and a["insights"]["avg_bill"] is None
    assert check["verified"]


def test_identical_rows_without_bill_are_real_sales():
    rows = [["date", "product", "city", "amount"],
            ["2026-11-01", "Rice", "Patna", 500],
            ["2026-11-01", "Rice", "Patna", 500]]
    _cr, a, _check = run_rows(rows)
    assert a["grand_total"] == 1000, a["grand_total"]


def test_no_cost_profit_not_invented():
    rows = [["date", "product", "city", "amount"],
            ["2026-11-01", "Rice", "Patna", 500],
            ["2026-11-02", "Dal", "Gaya", 300]]
    cr, a, check = run_rows(rows)
    assert a["has_cost"] is False
    assert a["decision_lines"] and "cost" in a["decision_lines"][0]
    summary = BataoAgent(use_llm=False).build_summary(cr, a, check)
    assert "Profit: cost price" in summary["hindi"]
    assert "₹0" not in summary["hindi"].splitlines()[1]


def test_all_negative_margin_not_positive():
    rows = [["date", "product", "city", "amount", "quantity", "cost_price"],
            ["2026-11-01", "Rice", "Patna", -500, -5, 80]]
    _cr, a, check = run_rows(rows)
    assert a["margin_pct"] == 0
    assert check["verified"]


def test_price_change_detected_with_counts():
    rows = [["date", "product", "city", "amount", "quantity", "cost_price"]]
    for day in range(1, 16):
        rows.append([f"2026-10-{day:02d}", "Oil 1l", "Patna", 180, 1, 150])
    for day in range(1, 16):
        rows.append([f"2026-11-{day:02d}", "Oil 1l", "Patna", 198, 1, 150])
    _cr, a, _check = run_rows(rows)
    changes = a["insights"]["price_changes"]
    assert changes and changes[0]["product"] == "Oil 1l", changes
    assert abs(changes[0]["change_pct"] - 10) < 0.1




def test_corrupt_excel_plain_message():
    with tempfile.NamedTemporaryFile("wb", suffix=".xlsx",
                                     delete=False) as f:
        f.write(b"not excel at all" * 50)
        path = f.name
    try:
        read_file(path)
        raise AssertionError("corrupt file was read")
    except ValueError as error:
        assert "kharab" in str(error), error


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for test in tests:
        test()
        print("PASS", test.__name__)
    print(f"\n{len(tests)}/{len(tests)} tests passed.")
