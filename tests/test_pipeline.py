# Tests for the one-click pipeline and messy files.
# Run: python tests/test_pipeline.py
# No extra library needed, plain Python only.
import datetime
import os
import sys
import tempfile

# Project root is one folder above this file.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import pandas as pd

from pipeline import (parse_args, result_summary, run_all,
                      save_anomalies_csv, save_report_files)

DEMO = os.path.join(BASE, "data", "demo_shop_sales.xlsx")


def _write_csv(rows, columns):
    # Write a small CSV to a temp file, return the path.
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".csv",
                                      mode="w", encoding="utf-8")
    tmp.write(",".join(columns) + "\n")
    for row in rows:
        tmp.write(",".join(str(v) for v in row) + "\n")
    tmp.close()
    return tmp.name


def _shop_rows(days=40, start=datetime.date(2026, 10, 1), amount=500.0):
    # A small steady shop: one product, one city, one bill a day.
    rows = []
    for i in range(days):
        day = start + datetime.timedelta(days=i)
        rows.append([day, "Atta 10kg", "Patna", amount, 1, f"B{i + 1}"])
    return rows


COLS = ["date", "product", "city", "amount", "quantity", "bill_no"]


def test_one_click_demo_end_to_end():
    # Sab kuch karo on the demo file: all 5 steps run, report is written,
    # the Checker verifies, and the forecast uses the holdout winner.
    result = run_all(DEMO, use_llm=False)
    assert result["status"] == "ok", result.get("message")
    assert result["steps"] == ["Safai", "Hisaab", "Sawaal", "ML", "Report"]
    assert result["check_result"]["verified"], result["check_result"]
    forecast = result["ml_result"]["forecast"]
    assert forecast["status"] == "ok", forecast
    assert forecast["method"] == "arima", forecast["method"]
    report = result["report"]
    assert len(report["workbook_bytes"]) > 1000, "workbook too small"
    assert len(report["summary_hindi"]) > 100, "Hindi summary too short"
    assert len(report["summary_english"]) > 100, "English summary too short"


def test_missing_amount_column_gives_hindi_message():
    # No rakam column at all: no crash, a plain Hindi message instead.
    path = _write_csv(_shop_rows(), ["date", "product", "city",
                                     "quantity", "bill_no"])
    result = run_all(path, use_llm=False)
    assert result["status"] == "error", result
    assert "rakam" in result["message"], result["message"]
    assert "crash" not in result["message"].lower()


def test_empty_file_gives_hindi_message():
    # Header only, zero rows: no crash, a plain Hindi message instead.
    path = _write_csv([], COLS)
    result = run_all(path, use_llm=False)
    assert result["status"] == "error", result
    assert "khali" in result["message"], result["message"]


def test_blank_lines_only_csv_gives_hindi_message():
    # Sirf blank lines wali CSV bhi khali hai: pandas ka English
    # error nahi, saaf Hindi message aana chahiye.
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".csv",
                                      mode="w", encoding="utf-8")
    tmp.write("\n\n   \n")
    tmp.close()
    result = run_all(tmp.name, use_llm=False)
    assert result["status"] == "error", result
    assert "khali" in result["message"], result["message"]


def test_blank_excel_sheet_gives_hindi_message():
    # Khali Excel sheet bhi khali file hai: crash nahi, saaf Hindi message.
    path = os.path.join(tempfile.mkdtemp(), "blank.xlsx")
    pd.DataFrame().to_excel(path, index=False)
    result = run_all(path, use_llm=False)
    assert result["status"] == "error", result
    assert "khali" in result["message"], result["message"]


def test_short_history_no_forecast_but_rest_works():
    # Only 20 days of history: forecast says no, but the rest still runs
    # and the Hindi note says 30 days are needed.
    path = _write_csv(_shop_rows(days=20), COLS)
    result = run_all(path, use_llm=False)
    assert result["status"] == "ok", result.get("message")
    assert result["ml_result"]["forecast"]["status"] != "ok"
    notes = " ".join(result["messages"])
    assert "30 din" in notes, notes
    assert len(result["report"]["workbook_bytes"]) > 1000


def test_missing_date_column_gives_hindi_message():
    # No date column: no crash, a plain Hindi message naming the column.
    path = _write_csv([[r[1], r[2], r[3], r[4], r[5]] for r in _shop_rows()],
                      ["product", "city", "amount", "quantity", "bill_no"])
    result = run_all(path, use_llm=False)
    assert result["status"] == "error", result
    assert "date" in result["message"], result["message"]


def test_result_summary_at_a_glance():
    # The glance box shows the same numbers as the analysis: grand total,
    # profit, 3 decision lines, and the Verified stamp from the Checker.
    result = run_all(DEMO, use_llm=False)
    assert result["status"] == "ok", result.get("message")
    glance = result_summary(result["analysis"], result["check_result"],
                            result["report"])
    assert glance["grand_total"] == "₹2,51,824", glance
    assert glance["total_profit"] == "₹37,138", glance
    assert glance["margin_pct"] == 14.7, glance
    assert len(glance["decision_lines"]) == 3, glance["decision_lines"]
    assert glance["verified"] is True, glance
    assert glance["stamp"] == "Verified ✓", glance
    assert glance["has_report"] is True
    # Without a Checker run there is no stamp — never pretend Verified.
    no_check = result_summary(result["analysis"], None, None)
    assert no_check["verified"] is False
    assert no_check["stamp"] is None
    assert no_check["has_report"] is False


def test_anomalies_csv_written_next_to_report():
    # Demo file ki 12 anomalies anomalies.csv me aati hain, report ke
    # saath wale folder me. Sugar stock-out wali row bhi honi chahiye.
    result = run_all(DEMO, use_llm=False)
    assert result["status"] == "ok", result.get("message")
    anomalies = result["ml_result"]["anomalies"]
    assert len(anomalies) == 12, len(anomalies)
    folder = tempfile.mkdtemp()
    path = save_anomalies_csv(anomalies, folder)
    assert path is not None and os.path.exists(path), path
    text = open(path, encoding="utf-8").read()
    assert text.splitlines()[0] == "Date,What,Cause,Action", text
    assert len(text.splitlines()) == 13, text  # header + 12 rows
    assert "Sugar 1kg" in text, text
    assert "Order stock" in text, text


def test_anomalies_csv_empty_returns_none():
    # Koi anomaly na ho to file nahi banti, None milta hai.
    folder = tempfile.mkdtemp()
    assert save_anomalies_csv([], folder) is None
    assert not os.path.exists(os.path.join(folder, "anomalies.csv"))


def test_save_report_files_to_output_folder():
    # --output folder: report + both summaries land in that folder.
    result = run_all(DEMO, use_llm=False)
    assert result["status"] == "ok", result.get("message")
    folder = tempfile.mkdtemp()
    out = os.path.join(folder, "my-report")
    paths = save_report_files(result["report"], out)
    for key in ("workbook", "hindi", "english"):
        assert os.path.exists(paths[key]), paths
        assert os.path.getsize(paths[key]) > 100, paths[key]
    with open(paths["hindi"], encoding="utf-8") as f:
        assert len(f.read()) > 100


def test_missing_product_column_gives_hindi_message():
    # No product column: no crash, a plain Hindi message naming the column.
    path = _write_csv([[r[0], r[2], r[3], r[4], r[5]] for r in _shop_rows()],
                      ["date", "city", "amount", "quantity", "bill_no"])
    result = run_all(path, use_llm=False)
    assert result["status"] == "error", result
    assert "product" in result["message"], result["message"]


def test_parse_args_no_llm_anywhere():
    # --no-llm file se pehle likho ya baad me, dono chalega.
    args = parse_args(["--no-llm", "sales.xlsx", "--output", "my-report"])
    assert args == {"path": "sales.xlsx", "use_llm": False,
                    "output": "my-report"}, args
    # Bina option ke: LLM on (key ho to), output yahi folder.
    args = parse_args(["sales.xlsx"])
    assert args == {"path": "sales.xlsx", "use_llm": True,
                    "output": "."}, args


def test_parse_args_bad_input_says_so():
    # File na do, --output ke baad folder na do, ya galat option do —
    # teeno par saaf message, chupchaap guess nahi.
    for argv in ([], ["sales.xlsx", "--output"], ["--fast", "sales.xlsx"]):
        try:
            parse_args(argv)
        except ValueError:
            pass
        else:
            raise AssertionError(f"no error for {argv}")


if __name__ == "__main__":
    tests = [test_one_click_demo_end_to_end,
             test_missing_amount_column_gives_hindi_message,
             test_empty_file_gives_hindi_message,
             test_blank_lines_only_csv_gives_hindi_message,
             test_blank_excel_sheet_gives_hindi_message,
             test_short_history_no_forecast_but_rest_works,
             test_missing_date_column_gives_hindi_message,
             test_missing_product_column_gives_hindi_message,
             test_anomalies_csv_written_next_to_report,
             test_anomalies_csv_empty_returns_none,
             test_result_summary_at_a_glance,
             test_save_report_files_to_output_folder,
             test_parse_args_no_llm_anywhere,
             test_parse_args_bad_input_says_so]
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
