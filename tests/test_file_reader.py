# Tests for the file reader. Run: python tests/test_file_reader.py
# No extra library needed, plain Python only.
import os
import sys
import tempfile

# Project root is one folder above this file.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import pandas as pd

from utils.file_reader import read_file


def _write_csv(text):
    # Write CSV text to a temp file, return the path.
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".csv",
                                      mode="w", encoding="utf-8")
    tmp.write(text)
    tmp.close()
    return tmp.name


def test_duplicate_columns_keep_first_only():
    # Two "Amount" columns: the first one wins, the copy is dropped.
    # Before this fix pandas renamed the copy "Amount.1", which showed up
    # as an unknown column in the health report.
    path = _write_csv("Date,Product,City,Amount,Amount\n"
                      "01/08/2026,Rice 1kg,Patna,100,999\n"
                      "02/08/2026,Rice 1kg,Patna,200,888\n")
    main = read_file(path)["main"]
    assert list(main.columns) == ["Date", "Product", "City", "Amount"], \
        list(main.columns)
    assert main["Amount"].tolist() == ["100", "200"], main["Amount"].tolist()


def test_duplicate_columns_in_excel_too():
    # Same rule for Excel: the copy column is dropped, first values kept.
    path = os.path.join(tempfile.mkdtemp(), "dup.xlsx")
    frame = pd.DataFrame([["01/08/2026", "Rice 1kg", "Patna", 100, 999],
                          ["02/08/2026", "Rice 1kg", "Patna", 200, 888]],
                         columns=["Date", "Product", "City", "Amount",
                                  "Amount"])
    frame.to_excel(path, index=False)
    main = read_file(path)["main"]
    assert list(main.columns) == ["Date", "Product", "City", "Amount"], \
        list(main.columns)
    assert main["Amount"].tolist() == ["100", "200"], main["Amount"].tolist()


def test_normal_file_unaffected():
    # No duplicates: columns come back exactly as written.
    path = _write_csv("Date,Product,City,Amount\n"
                      "01/08/2026,Rice 1kg,Patna,100\n")
    main = read_file(path)["main"]
    assert list(main.columns) == ["Date", "Product", "City", "Amount"], \
        list(main.columns)
    assert main["Amount"].tolist() == ["100"]


def test_missing_and_empty_files_say_so():
    # Bad paths should give a plain message, not a pandas traceback.
    for path in ["/tmp/no-such-sales-file.csv", _write_csv("")]:
        try:
            read_file(path)
            raise AssertionError(f"{path} was accepted")
        except ValueError as error:
            assert "File" in str(error), error

def test_text_file_delimiter_is_detected():
    # A .txt export may use commas or semicolons, not only tabs.
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".txt",
                                      mode="w", encoding="utf-8")
    tmp.write("Date;Product;City;Amount\n01/08/2026;Rice 1kg;Patna;100\n")
    tmp.close()
    main = read_file(tmp.name)["main"]
    assert list(main.columns) == ["Date", "Product", "City", "Amount"]
    assert main["Amount"].tolist() == ["100"]

def test_blank_lines_only_csv_says_empty():
    # Sirf khali lines wali file bhi khali hi hai — saaf message, crash nahi.
    try:
        read_file(_write_csv("\n\n   \n"))
        raise AssertionError("blank-lines file was accepted")
    except ValueError as error:
        assert "File" in str(error), error


if __name__ == "__main__":
    tests = [test_duplicate_columns_keep_first_only,
             test_duplicate_columns_in_excel_too,
             test_normal_file_unaffected,
             test_missing_and_empty_files_say_so,
             test_text_file_delimiter_is_detected,
             test_blank_lines_only_csv_says_empty]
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
