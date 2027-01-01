# Safai Agent: cleans a messy shop file and writes down every change.
import os
import re
import sys

# Let this file run on its own: python agents/cleaner.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
from rapidfuzz import fuzz

from utils.audit import AuditLog
from utils.file_reader import read_file
from utils.parse_dates import parse_date
from utils.parse_numbers import clean_number, clean_quantity
from utils.schema import map_columns

# Devanagari names of Bihar cities to Latin names. Only these fixed names, no guessing.
DEVANAGARI_CITIES = {
    "पटना": "Patna", "गया": "Gaya", "मुजफ्फरपुर": "Muzaffarpur",
    "भागलपुर": "Bhagalpur", "दरभंगा": "Darbhanga",
}

# Product words that mean the same thing.
PRODUCT_SYNONYMS = {"cheeni": "sugar", "chini": "sugar",
                    "aata": "atta", "atta": "atta"}

# Labels for the file's own total row. Exact labels only, never a product
# whose name merely contains the word total.
TOTAL_LABELS = {"total", "grand total", "total amount", "kul total", "कुल"}


def _display_name(raw):
    # Tidy a name for display: capitalise words, but leave units like 1kg alone.
    units = {"kg", "g", "gm", "ml", "l", "ltr", "litre", "pcs", "pc"}
    words = []
    for word in str(raw).split(" "):
        if not word:
            continue
        if word.lower() in units or word[0].isdigit():
            words.append(word.lower())
        else:
            words.append(word.capitalize())
    display = " ".join(words)
    # No space between a number and its unit: "10 kg" -> "10kg".
    return re.sub(r"(\d)\s+(kg|g|gm|ml|l|pcs)\b", r"\1\2", display,
                  flags=re.IGNORECASE)


def _clean_text(value):
    # Lowercase and strip spaces. Used before comparing names.
    return str(value).strip().lower()


def _normalise_product(value):
    # Lowercase, one space only, no space between number and unit ("10 kg" -> "10kg").
    text = _clean_text(value)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(\d)\s+(kg|g|gm|litre|ltr|l|ml|pcs|pc)\b", r"\1\2", text)
    words = text.split(" ")
    if words and words[0] in PRODUCT_SYNONYMS:
        words[0] = PRODUCT_SYNONYMS[words[0]]
    return " ".join(words)


class SafaiAgent:
    # The cleaner. It works in two passes: Profile first, then Clean.
    def __init__(self):
        self.audit = AuditLog()
        self.maybe_list = []  # things we are not sure about, user should confirm

    # PASS 1: read the file and show what is wrong BEFORE changing anything.
    def profile(self, df, column_map):
        report = {}
        report["rows"] = len(df)
        report["columns"] = list(df.columns)
        report["mapped"] = {c: r for c, r in column_map.items() if r}
        report["unknown_columns"] = [c for c, r in column_map.items() if r is None]
        report["maybe_columns"] = self.maybe_list
        # Count missing values in each column.
        report["missing"] = {}
        missing_words = {"", "na", "n/a", "none", "null", "nan", "nat"}
        for col in df.columns:
            blank = df[col].apply(
                lambda value: pd.isna(value)
                or str(value).strip().lower() in missing_words).sum()
            report["missing"][col] = int(blank)
        return report

    # Merge name variants into one name. Returns the cleaned column.
    # Phase 1: group spellings that are the same after cleaning.
    # Phase 2: merge groups that are close in spelling (fuzzy score 85+).
    # Score 70-85: maybe list, do NOT merge. Every change is in the audit log.
    def _merge_names(self, series, column_name, normalise):
        from collections import Counter
        # Count how often each spelling appears.
        raws = [str(value).strip() for value in series]
        counts = Counter([r for r in raws if r])

        def group_of(raw):
            # Devanagari names use the fixed table, never a guess.
            if raw in DEVANAGARI_CITIES:
                return DEVANAGARI_CITIES[raw].lower()
            return normalise(raw)

        # Phase 1: group by cleaned name.
        groups = {}
        for raw, count in counts.items():
            groups.setdefault(group_of(raw), {})[raw] = count
        # Phase 2: biggest group first, so it becomes the real name.
        merged_into = {}  # group name -> display name
        canonicals = []  # (group name, display name) already accepted
        for norm, raws_in_group in sorted(groups.items(),
                                          key=lambda kv: -sum(kv[1].values())):
            dev = [r for r in raws_in_group if r in DEVANAGARI_CITIES]
            if column_name == "product" and norm.split(" ")[0] in set(PRODUCT_SYNONYMS.values()):
                display = _display_name(norm)
            elif dev:
                display = DEVANAGARI_CITIES[dev[0]]
            else:
                top_raw = max(raws_in_group, key=lambda r: raws_in_group[r])
                display = _display_name(top_raw)
            # Compare with names we already accepted.
            best_name, best_score = None, 0
            for cnorm, cdisplay in canonicals:
                score = fuzz.ratio(norm, cnorm)
                if score > best_score:
                    best_name, best_score = cdisplay, score
            if best_score >= 85:
                merged_into[norm] = best_name
            elif best_score >= 70:
                self.maybe_list.append((column_name, display, best_name, best_score))
                canonicals.append((norm, display))
                merged_into[norm] = display
            else:
                canonicals.append((norm, display))
                merged_into[norm] = display
        # Write one audit row per spelling that changed.
        for raw, count in counts.items():
            display = merged_into[group_of(raw)]
            if raw != display:
                self.audit.add("Merged name spelling", column_name, raw, display,
                               "Same name after cleaning, or fuzzy match 85+",
                               "85+", count)
        return [merged_into[group_of(raw)] if raw else raw for raw in raws]

    # PASS 2: clean the file. Returns a dict with cleaned data and the audit log.
    def clean(self, df, column_map=None):
        if column_map is None:
            column_map, maybe, _unknown = map_columns(list(df.columns))
            self.maybe_list = list(maybe)
        report = self.profile(df, column_map)
        work = df.copy()
        # Rename columns to their role names. Unknown columns are kept as-is.
        rename = {c: r for c, r in column_map.items() if r}
        work = work.rename(columns=rename)
        rows_in = len(work)

        # Step 1: find the file's own "Total" row. It is not a sale, so it is
        # kept aside for the Checker, not counted in the totals.
        file_total = None
        if "product" in work.columns and "amount" in work.columns:
            labels = work["product"].astype(str).str.strip().str.lower()
            labels = labels.str.replace(r"[^\w\s]", "", regex=True)
            labels = labels.str.replace(r"\s+", " ", regex=True).str.strip()
            is_total = labels.isin(TOTAL_LABELS)
            if is_total.any():
                total_row = work[is_total].iloc[0]
                file_total, _note = clean_number(total_row["amount"])
                work = work[~is_total].copy()
                self.audit.add("Removed file Total row", "product", "TOTAL",
                               "kept aside for Checker",
                               "A Total row is not a sale", "sure", int(is_total.sum()))

        # Step 2: parse dates. Missing dates stay missing, never invented.
        ambiguous_dates = []
        unreadable_dates = []
        if "date" in work.columns:
            parsed = []
            for idx, value in work["date"].items():
                d, note = parse_date(value)
                if note == "ambiguous":
                    ambiguous_dates.append((idx, value))
                elif note == "unreadable":
                    unreadable_dates.append((idx, value))
                parsed.append(d)
            work["date"] = parsed
            self.audit.add("Parsed dates", "date",
                           f"{len(ambiguous_dates)} ambiguous, "
                           f"{len(unreadable_dates)} unreadable",
                           "dates parsed, ambiguous read as DD/MM",
                           "Day-first is the Indian default", "sure", len(work))
            from datetime import date as _date
            future = [d for d in parsed if d is not None and d > _date.today()]
            if future:
                self.audit.add("Flagged future dates", "date",
                               f"{len(future)} rows", "kept, date flagged",
                               "Date is in the future — check the year",
                               "sure", len(future))
            if unreadable_dates:
                self.audit.add("Flagged unreadable dates", "date",
                               f"{len(unreadable_dates)} rows", "kept, date left blank",
                               "Date could not be read, not invented", "sure",
                               len(unreadable_dates))

        # Step 3: parse numbers. Missing numbers stay missing, never invented.
        counts = {"missing": 0, "bad": 0, "interpreted": 0}
        for col, parser in [("amount", clean_number), ("unit_price", clean_number),
                            ("cost_price", clean_number), ("quantity", clean_quantity)]:
            if col not in work.columns:
                continue
            values = []
            for value in work[col]:
                number, note = parser(value)
                if note in counts:
                    counts[note] += 1
                values.append(number)
            work[col] = values
        if counts["missing"] or counts["bad"]:
            self.audit.add("Parsed numbers", "amount/quantity/price",
                           f"{counts['missing']} missing, {counts['bad']} unreadable",
                           "numbers parsed", "Missing is never filled with 0 or average",
                           "sure", counts["missing"] + counts["bad"])
        if counts["interpreted"]:
            self.audit.add("Interpreted number words", "amount",
                           f"{counts['interpreted']} values", "converted, e.g. 1.5 lakh",
                           "A suffix is a guess, so it is logged", "interpreted",
                           counts["interpreted"])

        # Step 4: rows with no amount cannot go in any total, so they are
        # excluded and counted. They are NOT filled with 0.
        missing_amount = 0
        if "amount" in work.columns:
            bad_amount = work["amount"].isna()
            missing_amount = int(bad_amount.sum())
            if missing_amount:
                self.audit.add("Excluded rows with no amount", "amount",
                               f"{missing_amount} rows", "excluded from totals",
                               "A missing number is never invented", "sure",
                               missing_amount)
                work = work[~bad_amount].copy()

        # Step 5: merge city spellings into one name per city.
        if "city" in work.columns:
            work["city"] = self._merge_names(work["city"], "city", _clean_text)
            # Missing city goes in the "Unknown" bucket, counted and shown.
            blank_city = (work["city"].astype(str).str.strip() == "")
            if blank_city.any():
                self.audit.add("Missing city", "city", f"{int(blank_city.sum())} rows",
                               "Unknown", "Kept in an Unknown bucket, not dropped",
                               "sure", int(blank_city.sum()))
                work.loc[blank_city, "city"] = "Unknown"

        # Step 6: merge product spellings into one name per product.
        if "product" in work.columns:
            work["product"] = self._merge_names(work["product"], "product",
                                                _normalise_product)
            blank_product = (work["product"].astype(str).str.strip() == "")
            if blank_product.any():
                self.audit.add("Missing product", "product",
                               f"{int(blank_product.sum())} rows", "Unknown",
                               "Kept in an Unknown bucket, not dropped",
                               "sure", int(blank_product.sum()))
                work.loc[blank_product, "product"] = "Unknown"

        # Step 7: remove exact duplicate bills (same bill, date, product, amount).
        duplicates_removed = 0
        key_cols = [c for c in ["bill_no", "date", "product", "amount"]
                    if c in work.columns]
        # Without bill numbers, two identical rows may be two real
        # sales. Only a shared bill number proves a duplicate.
        if "bill_no" in key_cols and len(key_cols) >= 3:
            before = len(work)
            if "bill_no" in key_cols:
                # Blank bill numbers cannot prove two sales are one bill.
                has_bill = work["bill_no"].astype(str).str.strip() != ""
                work = pd.concat([
                    work[has_bill].drop_duplicates(subset=key_cols, keep="first"),
                    work[~has_bill],
                ]).sort_index()
            else:
                pass
            duplicates_removed = before - len(work)
            if duplicates_removed:
                self.audit.add("Removed duplicate bills", "bill_no",
                               f"{duplicates_removed} rows", "removed, first copy kept",
                               "Same bill no, date, product and amount", "sure",
                               duplicates_removed)

        report["rows_in"] = rows_in
        report["rows_out"] = len(work)
        report["duplicates_removed"] = duplicates_removed
        report["missing_amount_excluded"] = missing_amount
        report["ambiguous_dates"] = len(ambiguous_dates)
        report["file_total"] = file_total
        return {
            "cleaned": work.reset_index(drop=True),
            "audit": self.audit.rows,
            "profile": report,
            "maybe": self.maybe_list,
            "file_total": file_total,
            "ambiguous_dates": ambiguous_dates,
            "unreadable_dates": unreadable_dates,
        }


# Run the cleaner on a file from the command line.
if __name__ == "__main__":
    import sys
    path = sys.argv[1]
    agent = SafaiAgent()
    data = read_file(path)
    result = agent.clean(data["main"])
    print(f"File: {path}  (main sheet: {data['main_sheet']})")
    print(f"Rows in: {result['profile']['rows_in']}, rows out: {result['profile']['rows_out']}")
    print(f"Duplicates removed: {result['profile']['duplicates_removed']}")
    print(f"Missing amount excluded: {result['profile']['missing_amount_excluded']}")
    print(f"Ambiguous dates: {result['profile']['ambiguous_dates']}")
    print(f"File Total row said: {result['file_total']}")
    print(f"Audit entries: {len(result['audit'])}")
