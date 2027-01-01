# Read a messy shop file: CSV, Excel, TSV. Never guess, report problems plainly.
import csv
import os
import re

import pandas as pd

# File types we can read.
READABLE = {".csv", ".xlsx", ".xls", ".tsv", ".txt"}
# Encodings to try, in order.
ENCODINGS = ["utf-8", "utf-8-sig", "latin-1"]


def _dedupe_columns(df):
    # Same column name twice (two "Amount" columns): pandas renames the
    # second one "Amount.1", which then shows up as an unknown column.
    # Keep the first one only — a duplicate column is a copy, not new data.
    # Note: the ".1" suffix IS the pandas rename, so strip it to spot the dup.
    seen = set()
    keep = []
    for col in df.columns:
        match = re.match(r"^(.*)\.\d+$", str(col))
        base = match.group(1) if match else col
        if match and base in seen:
            continue  # pandas-renamed copy of a column we already kept
        seen.add(base)
        keep.append(col)
    return df[keep]


def _read_csv(path, encoding):
    # Detect the delimiter (comma, semicolon or tab) from the first lines.
    with open(path, "r", encoding=encoding, errors="replace") as f:
        sample = f.read(2048)
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=[",", ";", "\t"])
        sep = dialect.delimiter
    except csv.Error:
        sep = ","
    return _dedupe_columns(pd.read_csv(path, sep=sep, encoding=encoding,
                                       dtype=str, keep_default_na=False))


def read_file(path):
    # Returns a dict: file_type, sheets, main_sheet, main (the main sheet).
    # Everything is read as text, so our own parsers can read the messy values.
    if not os.path.isfile(path):
        raise ValueError("File nahi mili — sahi file path do. (File not found.)")
    if os.path.getsize(path) == 0:
        raise ValueError("File khali hai — sales wali file do. (File is empty.)")
    ext = os.path.splitext(str(path))[1].lower()
    if ext in (".pdf", ".jpg", ".jpeg", ".png"):
        raise ValueError("Ye file main padh nahi sakta — Excel ya CSV do. (No OCR.)")
    if ext == ".ods":
        raise ValueError("ODS file ka support abhi nahi hai — file ko .xlsx me save karke do.")
    if ext not in READABLE:
        raise ValueError(f"File type {ext} support nahi hai — CSV ya Excel do.")
    if ext in (".csv", ".txt", ".tsv"):
        # Sirf blank lines/spaces wali file bhi khali hi hai.
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if not f.read().strip():
                raise ValueError("File khali hai — sales wali file do. "
                                 "(File is empty.)")
    if ext in (".csv", ".txt"):
        last_error = None
        for enc in ENCODINGS:
            try:
                df = _read_csv(path, enc)
                return {"file_type": ext, "sheets": {"Sheet1": df},
                        "main_sheet": "Sheet1", "main": df}
            except Exception as e:
                last_error = e
        raise ValueError(f"File cannot be read with any encoding: {last_error}")
    if ext == ".tsv":
        try:
            df = pd.read_csv(path, sep="\t", encoding="utf-8", dtype=str,
                             keep_default_na=False)
        except Exception:
            raise ValueError("Ye file padh nahi sakta — sahi TSV/CSV do.")
        df = _dedupe_columns(df)
        return {"file_type": ext, "sheets": {"Sheet1": df},
                "main_sheet": "Sheet1", "main": df}
    # Excel: read ALL sheets. The sheet with the most data rows is the main sales sheet.
    engine = "openpyxl" if ext == ".xlsx" else "xlrd"
    try:
        xls = pd.ExcelFile(path, engine=engine)
    except Exception:
        raise ValueError("Ye Excel file khul nahi rahi — file kharab ho "
                         "sakti hai. Sahi .xlsx ya CSV file do.")
    sheets = {}
    for name in xls.sheet_names:
        sheets[name] = _dedupe_columns(pd.read_excel(
            xls, sheet_name=name, dtype=str, keep_default_na=False))
    main_sheet = max(sheets, key=lambda n: len(sheets[n]))
    return {"file_type": ext, "sheets": sheets,
            "main_sheet": main_sheet, "main": sheets[main_sheet]}
