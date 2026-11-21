# Tests for the Sawaal Agent. Run: python tests/test_checker.py
# No extra library needed, plain Python only.
import copy
import os
import sys
import tempfile

# Project root is one folder above this file.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from agents.analyst import HisaabAgent
from agents.checker import SawaalAgent
from agents.cleaner import SafaiAgent
from utils.file_reader import read_file

DEMO = os.path.join(BASE, "data", "demo_shop_sales.xlsx")

_CACHE = {}


def load_all():
    # Read the demo file, clean it with Safai, analyse it with Hisaab.
    # Done once, every test uses the same result.
    if "all" not in _CACHE:
        data = read_file(DEMO)
        clean_result = SafaiAgent().clean(data["main"])
        stock = None
        for name, sheet in data["sheets"].items():
            if "stock" in name.lower():
                stock = sheet
        analysis = HisaabAgent().analyse(clean_result["cleaned"], stock)
        _CACHE["all"] = (analysis, clean_result, DEMO)
    return _CACHE["all"]


def check_named(report, name):
    # Find one check by name.
    for check in report["checks"]:
        if check["name"] == name:
            return check
    raise AssertionError(f"no check named {name!r} in the report")


def test_file_total_row_caught():
    # The file's wrong Total row (Rs 8,45,000) must be caught by the Checker.
    # The real total is Rs 2,51,824. The catch must NOT block the Verified stamp.
    analysis, clean_result, path = load_all()
    report = SawaalAgent().verify(analysis, clean_result, path)
    assert report["file_total"] == 845000, \
        f"file Total row was {report['file_total']}, expected 845000"
    joined = " ".join(report["findings"])
    assert "₹8,45,000" in joined, f"finding does not name the file Total: {joined}"
    assert "₹2,51,824" in joined, f"finding does not name the real total: {joined}"
    assert "CAUGHT" in joined, "finding does not say the Total row was caught"
    assert report["verified"], "correct Analyst output was not verified"


def test_tampered_numbers_fail():
    # Change the Analyst's grand total by Rs 1,000. The Checker must fail,
    # and its failure note must name the exact difference.
    analysis, clean_result, path = load_all()
    tampered = copy.deepcopy(analysis)
    tampered["grand_total"] = 252824.0  # real total is 251824, +1000
    report = SawaalAgent().verify(tampered, clean_result, path)
    assert not report["verified"], "tampered numbers were verified"
    assert not check_named(report, "Grand total")["passed"], \
        "grand total check passed on tampered numbers"
    joined = " ".join(report["failure_notes"])
    assert "₹2,52,824" in joined, f"note does not name the tampered total: {joined}"
    assert "₹2,51,824" in joined, f"note does not name the real total: {joined}"
    assert "₹1,000" in joined, f"note does not name the difference: {joined}"


def test_checker_loop_fixes():
    # Tamper the numbers, then let the loop send it back and fix it.
    # The fix is the correct Analyst result. Round 2 must verify.
    analysis, clean_result, path = load_all()
    tampered = copy.deepcopy(analysis)
    tampered["grand_total"] = 252824.0
    report = SawaalAgent().verify_with_loop(
        tampered, clean_result, path, fixer=lambda _r: load_all()[0])
    assert report["verified"], "loop did not verify after the fix"
    assert report["rounds"] == 2, f"expected 2 rounds, got {report['rounds']}"


def test_checker_loop_gives_up():
    # The fixer keeps returning the same wrong numbers. After 2 send-backs,
    # the report must say so plainly instead of pretending everything is fine.
    analysis, clean_result, path = load_all()
    tampered = copy.deepcopy(analysis)
    tampered["grand_total"] = 252824.0
    report = SawaalAgent().verify_with_loop(
        tampered, clean_result, path, fixer=lambda _r: tampered)
    assert not report["verified"], "bad numbers were verified"
    assert report["rounds"] == 3, f"expected 3 rounds, got {report['rounds']}"
    assert "After 2 rounds of send-back" in report["plain_failure"], \
        f"plain failure message missing: {report.get('plain_failure')}"
    assert "Grand total" in report["plain_failure"], \
        "plain failure message does not list the failing check"


def test_verified_on_correct_output():
    # On the correct Analyst output, every check passes and the stamp is Verified.
    # Running twice gives the same result — the Checker is deterministic.
    analysis, clean_result, path = load_all()
    agent = SawaalAgent()
    first = agent.verify(analysis, clean_result, path)
    second = agent.verify(analysis, clean_result, path)
    assert first["verified"], "correct output was not verified"
    assert first["stamp"] == "Verified ✓", f"stamp was {first['stamp']!r}"
    assert all(c["passed"] for c in first["checks"]), \
        "not all checks passed on correct output"
    assert not first["failure_notes"], "failure notes on correct output"
    assert [c["name"] for c in first["checks"]] == \
           [c["name"] for c in second["checks"]], "checks differ between runs"
    assert first["recomputed_total"] == second["recomputed_total"], \
        "recomputed total differs between runs"


def test_row_count_equation():
    # 479 raw rows - 12 duplicates - 8 no-amount - 1 Total row = 458 cleaned.
    analysis, clean_result, path = load_all()
    report = SawaalAgent().verify(analysis, clean_result, path)
    check = check_named(report, "Row count")
    assert check["passed"], f"row count check failed: {check['detail']}"
    for number in ["479", "12", "8", "458"]:
        assert number in check["detail"], \
            f"row count detail misses {number}: {check['detail']}"


def test_amount_price_mismatch_listed():
    # A small file with one wrong amount: qty 3 x price 100 = 300, but the
    # file says 500. The Checker must list that row.
    csv_text = (
        "Date,Bill No,Product,City,Qty,Price,Amount,Cost Price\n"
        "2026-11-02,B1,Atta 10kg,Patna,2,500,1000,400\n"
        "2026-11-02,B2,Sugar 1kg,Patna,3,100,500,70\n"
        "2026-11-02,B3,Chawal 5kg,Patna,1,300,300,240\n"
        "2026-11-09,B4,Atta 10kg,Gaya,1,500,500,400\n"
        "2026-11-09,B5,Tea 250g,Gaya,4,50,200,35\n"
        "2026-11-09,B6,Sugar 1kg,Muzaffarpur,2,100,200,70\n"
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv",
                                     delete=False) as tmp:
        tmp.write(csv_text)
        tmp_path = tmp.name
    try:
        data = read_file(tmp_path)
        clean_result = SafaiAgent().clean(data["main"])
        analysis = HisaabAgent().analyse(clean_result["cleaned"])
        report = SawaalAgent().verify(analysis, clean_result, tmp_path)
        joined = " ".join(report["findings"])
        assert "B2" in joined, f"bad row B2 not listed: {joined}"
        assert "Sugar 1kg" in joined, f"bad product not listed: {joined}"
        assert "₹500" in joined, f"wrong amount not listed: {joined}"
        assert "₹300" in joined, f"expected amount not listed: {joined}"
    finally:
        os.unlink(tmp_path)


def test_sample_rows_traced():
    # 10 sampled cleaned rows must all trace back to the raw file.
    analysis, clean_result, path = load_all()
    report = SawaalAgent().verify(analysis, clean_result, path)
    check = check_named(report, "Sample rows")
    assert check["passed"], f"sample rows check failed: {check['detail']}"
    assert "10 of 10" in check["detail"], \
        f"sample check did not trace 10 rows: {check['detail']}"


if __name__ == "__main__":
    tests = [test_file_total_row_caught, test_tampered_numbers_fail,
             test_checker_loop_fixes, test_checker_loop_gives_up,
             test_verified_on_correct_output, test_row_count_equation,
             test_amount_price_mismatch_listed, test_sample_rows_traced]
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
