# Tests for the Batao Agent. Run: python tests/test_reporter.py
# No extra library needed, plain Python only.
import io
import os
import sys

# Project root is one folder above this file.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from openpyxl import load_workbook

from agents.analyst import HisaabAgent
from agents.checker import SawaalAgent
from agents.cleaner import SafaiAgent
from agents.reporter import (FINAL_LINE_EN, FINAL_LINE_HI, PRIVACY_EN,
                             PRIVACY_HI, BataoAgent)
from utils.file_reader import read_file

DEMO = os.path.join(BASE, "data", "demo_shop_sales.xlsx")

_CACHE = {}


def load_all():
    # Read the demo file, clean it with Safai, analyse it with Hisaab,
    # check it with Sawaal. Done once, every test uses the same result.
    if "all" not in _CACHE:
        data = read_file(DEMO)
        clean_result = SafaiAgent().clean(data["main"])
        stock = None
        for name, sheet in data["sheets"].items():
            if "stock" in name.lower():
                stock = sheet
        analysis = HisaabAgent().analyse(clean_result["cleaned"], stock)
        check = SawaalAgent().verify(analysis, clean_result, DEMO)
        _CACHE["all"] = (analysis, clean_result, check)
    return _CACHE["all"]


def workbook_bytes():
    # Build the workbook once, load it back with openpyxl.
    analysis, clean_result, check = load_all()
    raw = BataoAgent(use_llm=False).build_workbook(
        clean_result, analysis, check)
    return load_workbook(io.BytesIO(raw))


def test_workbook_has_four_sheets():
    # The workbook has exactly 4 sheets: Clean Data, Dashboard, Audit Log,
    # Forecast. The Forecast sheet arrived with the ML step.
    wb = workbook_bytes()
    assert wb.sheetnames == ["Clean Data", "Dashboard", "Audit Log",
                             "Forecast"], f"sheets were {wb.sheetnames}"


def test_dashboard_headlines_are_formulas():
    # Headline numbers on the Dashboard must be live formulas, never
    # hard-coded totals. If the owner changes a value, the total must update.
    wb = workbook_bytes()
    dash = wb["Dashboard"]
    grand = dash["B3"].value
    assert isinstance(grand, str) and grand.startswith("=SUM("), \
        f"grand total is not a SUM formula: {grand!r}"
    assert "251824" not in str(grand), "grand total is hard-coded in the formula"
    profit = dash["B4"].value
    assert isinstance(profit, str) and profit.startswith("=SUM("), \
        f"total profit is not a SUM formula: {profit!r}"
    margin = dash["B5"].value
    assert isinstance(margin, str) and margin.startswith("=IF("), \
        f"margin is not a formula: {margin!r}"
    # City and month totals are SUMIF formulas on the Clean Data sheet.
    found_sumif = 0
    for row in dash.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("=SUMIF("):
                found_sumif += 1
    assert found_sumif >= 9, f"only {found_sumif} SUMIF formulas, expected 9+"
    assert "Clean Data" in str(grand), "formula does not read the Clean Data sheet"


def test_clean_data_row_count():
    # The Clean Data sheet must hold exactly the cleaned rows: 458, plus header.
    wb = workbook_bytes()
    clean = wb["Clean Data"]
    assert clean.max_row - 1 == 458, \
        f"Clean Data has {clean.max_row - 1} rows, expected 458"
    # The Audit Log sheet must hold one row per audit entry, plus header.
    analysis, clean_result, check = load_all()
    audit = wb["Audit Log"]
    assert audit.max_row - 1 == len(clean_result["audit"]), \
        (f"Audit Log has {audit.max_row - 1} rows, "
         f"expected {len(clean_result['audit'])}")


def test_summaries_both_languages():
    # The summary exists in Hindi AND in English, with the same rupee numbers.
    analysis, clean_result, check = load_all()
    result = BataoAgent(use_llm=False).report(clean_result, analysis, check)
    hindi, english = result["summary_hindi"], result["summary_english"]
    assert hindi and english, "one of the summaries is empty"
    for number in ["₹2,51,824", "₹37,138", "₹28,803", "₹8,681"]:
        assert number in hindi, f"Hindi summary misses {number}"
        assert number in english, f"English summary misses {number}"
    # Both end with the decision lines, then the final-decision line.
    assert FINAL_LINE_HI in hindi, "Hindi summary misses the final line"
    assert FINAL_LINE_EN in english, "English summary misses the final line"
    assert PRIVACY_HI in hindi, "Hindi summary misses the privacy line"
    assert PRIVACY_EN in english, "English summary misses the privacy line"
    # The Checker stamp and the caught Total row are in both versions.
    assert "Verified ✓" in hindi, "Hindi summary misses the Verified stamp"
    assert "Verified ✓" in english, "English summary misses the Verified stamp"
    assert "₹8,45,000" in hindi, "Hindi summary misses the caught Total row"
    assert "₹8,45,000" in english, "English summary misses the caught Total row"


def test_template_fallback_with_no_key():
    # With no API key in the environment, the LLM path must fall back to
    # templates, and the summaries must be identical to no-LLM mode.
    if "GEMINI_API_KEY" in os.environ:
        del os.environ["GEMINI_API_KEY"]
    analysis, clean_result, check = load_all()
    agent = BataoAgent(use_llm=True)
    result = agent.report(clean_result, analysis, check)
    assert not result["used_llm"], "LLM was used with no API key"
    plain = BataoAgent(use_llm=False).report(clean_result, analysis, check)
    assert result["summary_hindi"] == plain["summary_hindi"], \
        "fallback Hindi summary differs from the template"
    assert result["summary_english"] == plain["summary_english"], \
        "fallback English summary differs from the template"


def test_no_llm_mode():
    # No-LLM mode (templates only, fully offline) still gives complete
    # summaries and a workbook, and never claims the LLM was used.
    analysis, clean_result, check = load_all()
    result = BataoAgent(use_llm=False).report(clean_result, analysis, check)
    assert not result["used_llm"], "no-LLM mode claims the LLM was used"
    assert "Faisle" in result["summary_hindi"], "Hindi summary has no decisions"
    assert "Decisions" in result["summary_english"], \
        "English summary has no decisions"
    assert len(result["workbook_bytes"]) > 10000, "workbook bytes look too small"


def test_basket_pairs_appear_in_both_summaries():
    # Basket pairs used to live only in the app. Now they are in both
    # summaries too, with bills and confidence. No pairs = no section.
    from ml.basket import basket_analysis
    analysis, clean_result, check = load_all()
    pairs = basket_analysis(clean_result["cleaned"])
    assert len(pairs) == 2, pairs
    result = BataoAgent(use_llm=False).report(clean_result, analysis, check,
                                              pairs=pairs)
    for text in (result["summary_hindi"], result["summary_english"]):
        assert "Rice 1kg + Atta 10kg" in text, text
        assert "11 bills" in text, text
        assert "40%" in text, text
        assert "Biscuits 200g + Sugar 1kg" in text, text
    plain = BataoAgent(use_llm=False).report(clean_result, analysis, check)
    assert "Saath me bikta hai" not in plain["summary_hindi"], plain
    assert "Bought together" not in plain["summary_english"], plain


def test_workbook_without_checker():
    # If the Checker has not run yet, the workbook still builds and the
    # Dashboard says so plainly instead of pretending it was verified.
    analysis, clean_result, check = load_all()
    raw = BataoAgent(use_llm=False).build_workbook(
        clean_result, analysis, check_report=None)
    wb = load_workbook(io.BytesIO(raw))
    dash = wb["Dashboard"]
    values = [c.value for row in dash.iter_rows() for c in row]
    assert "Not run yet" in values, "Dashboard does not say the Checker ran"


if __name__ == "__main__":
    tests = [test_workbook_has_four_sheets,
             test_dashboard_headlines_are_formulas,
             test_clean_data_row_count,
             test_summaries_both_languages,
             test_template_fallback_with_no_key,
             test_no_llm_mode,
             test_basket_pairs_appear_in_both_summaries,
             test_workbook_without_checker]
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
