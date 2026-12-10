# Tests for the Safai Agent. Run: python tests/test_cleaner.py
# No extra library needed, plain Python only.
import os
import sys

# Project root is one folder above this file.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from agents.cleaner import SafaiAgent
from utils.file_reader import read_file
from utils.parse_dates import parse_date
from utils.parse_numbers import clean_number, clean_quantity
from utils.schema import map_columns

DEMO = os.path.join(BASE, "data", "demo_shop_sales.xlsx")


def load_cleaned():
    # Read the demo file and run the cleaner once. Every test uses this.
    agent = SafaiAgent()
    result = agent.clean(read_file(DEMO)["main"])
    return result


def test_duplicates_removed():
    # 12 duplicate bills are planted. All 12 must go, nothing else.
    result = load_cleaned()
    assert result["profile"]["duplicates_removed"] == 12, \
        f"expected 12 duplicates removed, got {result['profile']['duplicates_removed']}"
    # Rows out = rows in - 12 duplicates - 8 no-amount - 1 Total row.
    assert result["profile"]["rows_out"] == result["profile"]["rows_in"] - 21, \
        "row count does not add up"


def test_city_merges():
    # Patna in 6 forms, Gaya in 3, Muzaffarpur in 4. All become one name each.
    result = load_cleaned()
    cities = set(result["cleaned"]["city"])
    assert cities == {"Patna", "Gaya", "Muzaffarpur", "Unknown"}, \
        f"cities after cleaning: {cities}"
    for bad in ["PATNA", "patna", "पटना", "Patn a", "GAYA", "MUZAFFARPUR",
                "मुजफ्फरपुर", "gaya "]:
        assert bad not in cities, f"spelling {bad!r} was not merged"


def test_ambiguous_dates_flagged():
    # 3 dates can be read two ways (05/06/2026 etc). All 3 must be flagged.
    result = load_cleaned()
    flagged = [str(v) for _idx, v in result["ambiguous_dates"]]
    for planted in ["05/06/2026", "03/04/2026", "07/08/2026"]:
        assert planted in flagged, f"ambiguous date {planted} was not flagged"
    assert len(result["ambiguous_dates"]) >= 3, "no ambiguous dates flagged"


def test_missing_amounts_excluded():
    # 8 rows have no amount. They are excluded and counted, never filled with 0.
    result = load_cleaned()
    assert result["profile"]["missing_amount_excluded"] == 8, \
        f"expected 8 missing amounts, got {result['profile']['missing_amount_excluded']}"
    assert result["cleaned"]["amount"].isna().sum() == 0, \
        "cleaned data still has missing amounts"
    # The audit log must say 8 rows were excluded.
    entries = [e for e in result["audit"] if e["what"] == "Excluded rows with no amount"]
    assert entries and int(entries[0]["rows_affected"]) == 8, "audit log misses the 8 rows"


def test_audit_log_complete():
    # Every audit entry must have all 9 fields, and the big changes must be logged.
    result = load_cleaned()
    fields = {"when", "who", "what", "where", "old_value", "new_value",
              "why", "confidence", "rows_affected"}
    for entry in result["audit"]:
        assert set(entry.keys()) == fields, f"audit entry missing fields: {entry}"
    whats = [e["what"] for e in result["audit"]]
    for needed in ["Removed duplicate bills", "Merged name spelling",
                   "Excluded rows with no amount", "Removed file Total row"]:
        assert needed in whats, f"audit log has no entry for: {needed}"


def test_file_total_row_kept_aside():
    # The file's wrong Total row (Rs 8,45,000) is kept aside for the Checker.
    result = load_cleaned()
    assert result["file_total"] == 845000, \
        f"file Total row said {result['file_total']}, expected 845000"
    assert "TOTAL" not in set(result["cleaned"]["product"]), \
        "Total row leaked into the cleaned data"


def test_schema_messy_headers():
    # Hindi headers, English headers and typos must all map to the right role.
    # One column per role: two columns meaning "amount" cannot both take it.
    mapping, _maybe, _unknown = map_columns(
        ["seles", "quntity", "Bill No.", "  city  ", "tarikh", "prce", "custmer"])
    assert mapping["seles"] == "amount", "typo 'seles' did not map to amount"
    assert mapping["quntity"] == "quantity", "typo 'quntity' did not map"
    assert mapping["Bill No."] == "bill_no", "'Bill No.' did not map"
    assert mapping["  city  "] == "city", "spaced header did not map"
    assert mapping["tarikh"] == "date", "Hindi 'tarikh' did not map to date"
    assert mapping["prce"] == "unit_price", "typo 'prce' did not map to price"
    assert mapping["custmer"] == "customer", "typo 'custmer' did not map"
    # Hindi "sales" and "Amt (Rs)" also mean amount, checked on their own.
    assert map_columns(["बिक्री"])[0]["बिक्री"] == "amount", \
        "Hindi header did not map"
    assert map_columns(["Amt (Rs)"])[0]["Amt (Rs)"] == "amount", \
        "'Amt (Rs)' did not map to amount"


def test_rs_dot_amounts_parse():
    # "Rs. 500" used to come back "bad" — the dot after Rs was left
    # behind (". 500"), which float() cannot read. All of these must parse.
    cases = {"Rs. 1,250.50": 1250.50, "Rs. 500": 500.0,
             "Rs. 1,250/-": 1250.0, "Rs. 0.50": 0.50,
             "Rs. 1,23,456.75": 123456.75}
    for text, expected in cases.items():
        number, note = clean_number(text)
        assert number == expected, f"{text!r} -> {number} ({note})"
        assert note == "ok", f"{text!r} note was {note}"
    # Old shapes still work, nothing regressed.
    assert clean_number("Rs 1,250") == (1250.0, "ok")
    assert clean_number("1.5k") == (1500.0, "interpreted")
    assert clean_number("(1,200)") == (-1200.0, "ok")


def test_non_finite_amounts_are_not_money():
    # Spreadsheet blanks can arrive as NaN; True and infinity are not amounts.
    assert clean_number(float("nan")) == (None, "missing")
    assert clean_number(float("inf")) == (None, "bad")
    assert clean_number(True) == (None, "bad")
    assert clean_number("inf") == (None, "bad")

def test_amount_words_rupees_only_parse():
    # Common bill wording should not make a clear amount unreadable.
    assert clean_number("500 rupees only") == (500.0, "ok")
    assert clean_number("Rs. 1,250 rupees") == (1250.0, "ok")

def test_quantity_units_parse():
    # Quantity columns often carry the unit in the same cell.
    assert clean_quantity("5 packets") == (5.0, "ok")
    assert clean_quantity("12 pieces") == (12.0, "ok")
    assert clean_quantity("3 boxes") == (3.0, "ok")
    assert clean_quantity("2 kg.") == (2.0, "ok")

def test_more_date_shapes_parse():
    # Short years, dotted dates and Hindi months with a comma are common.
    assert parse_date("13-08-26")[0].isoformat() == "2026-08-13"
    assert parse_date("13.08.2026")[0].isoformat() == "2026-08-13"
    assert parse_date("5 जनवरी, 2026")[0].isoformat() == "2026-01-05"
    assert parse_date("05 Aug. 2026")[0].isoformat() == "2026-08-05"

def test_audit_log_save_load_and_validation():
    # Saving creates the folder; bad row counts are rejected plainly.
    import tempfile
    from utils.audit import AuditLog
    log = AuditLog()
    log.add("Parsed dates", "date", "bad", "blank", "not invented", "sure", 2)
    path = os.path.join(tempfile.mkdtemp(), "nested", "audit.csv")
    log.save(path)
    assert AuditLog.load(path)[0]["rows_affected"] == "2"
    try:
        log.add("Bad", "date", "", "", "test", "sure", -1)
        raise AssertionError("negative rows_affected was accepted")
    except ValueError:
        pass

def test_schema_common_shop_headers():
    # Headers from common billing exports should map without fuzzy guessing.
    mapping, _maybe, _unknown = map_columns([
        "Invoice Date", "Item Description", "Qty Sold", "Selling Price",
        "Net Amount", "Order ID", "Party Name", "Purchase Rate"])
    assert list(mapping.values()) == [
        "date", "product", "quantity", "unit_price", "amount",
        "bill_no", "customer", "cost_price"], mapping

def test_profile_counts_all_missing_shapes():
    # Excel blanks may be None or NaN, not only empty text.
    import pandas as pd
    frame = pd.DataFrame({"Date": ["01/08/2026", None, float("nan"), "NA"]})
    report = SafaiAgent().profile(frame, {"Date": "date"})
    assert report["missing"]["Date"] == 3, report

def test_grand_total_row_kept_aside():
    # "Grand Total:" is the file total, but a real product containing
    # the word Total must stay in the sales data.
    import pandas as pd
    frame = pd.DataFrame([
        ["01/08/2026", "Rice 1kg", "Patna", "100"],
        ["01/08/2026", "Total Care Soap", "Patna", "50"],
        ["", "Grand Total:", "", "999"],
    ], columns=["Date", "Product", "City", "Amount"])
    result = SafaiAgent().clean(frame)
    assert result["file_total"] == 999, result
    assert set(result["cleaned"]["product"]) == {"Rice 1kg", "Total Care Soap"}

def test_missing_product_goes_to_unknown():
    # A sale with no product name is kept and shown, never silently dropped.
    import pandas as pd
    frame = pd.DataFrame([
        ["01/08/2026", "", "Patna", "100"],
        ["01/08/2026", "Rice 1kg", "Patna", "200"],
    ], columns=["Date", "Product", "City", "Amount"])
    result = SafaiAgent().clean(frame)
    assert set(result["cleaned"]["product"]) == {"Unknown", "Rice 1kg"}
    assert any(e["what"] == "Missing product" for e in result["audit"])

def test_blank_bill_numbers_are_not_duplicates():
    # Same product and amount can be two real sales when bill no is blank.
    import pandas as pd
    frame = pd.DataFrame([
        ["01/08/2026", "Rice 1kg", "Patna", "100", ""],
        ["01/08/2026", "Rice 1kg", "Patna", "100", ""],
        ["01/08/2026", "Rice 1kg", "Patna", "100", "B1"],
        ["01/08/2026", "Rice 1kg", "Patna", "100", "B1"],
    ], columns=["Date", "Product", "City", "Amount", "Bill No"])
    result = SafaiAgent().clean(frame)
    assert result["profile"]["duplicates_removed"] == 1, result["profile"]
    assert len(result["cleaned"]) == 3, result["cleaned"]

def test_demo_has_multi_item_bills():
    # v2 D2: about 35% of bills have 2-4 product rows under the same Bill No.
    result = load_cleaned()
    bills = result["cleaned"]["Bill No"] if "Bill No" in result["cleaned"] else result["cleaned"]["bill_no"]
    multi = bills.duplicated(keep=False).sum()
    assert multi > 100, f"only {multi} rows are in multi-item bills"


if __name__ == "__main__":
    tests = [test_duplicates_removed, test_city_merges,
             test_ambiguous_dates_flagged, test_missing_amounts_excluded,
             test_audit_log_complete, test_file_total_row_kept_aside,
             test_schema_messy_headers, test_demo_has_multi_item_bills,
             test_rs_dot_amounts_parse,
             test_non_finite_amounts_are_not_money,
             test_amount_words_rupees_only_parse,
             test_quantity_units_parse,
             test_more_date_shapes_parse,
             test_audit_log_save_load_and_validation,
             test_schema_common_shop_headers,
             test_profile_counts_all_missing_shapes,
             test_grand_total_row_kept_aside,
             test_missing_product_goes_to_unknown,
             test_blank_bill_numbers_are_not_duplicates]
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
