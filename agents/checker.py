# Sawaal Agent: counts everything again, independently. If a number is wrong, send it back.
import os
import random
import re
import sys

# Let this file run on its own: python agents/checker.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from agents.analyst import inr
from utils.file_reader import read_file
from utils.parse_dates import parse_date
from utils.parse_numbers import clean_number, clean_quantity
from utils.schema import map_columns

# How close is close enough: Rs 1 or 0.1%, whichever is larger. Rounding only.
TOL_RUPEES = 1.0
TOL_PCT = 0.1
# How many cleaned rows to trace back to the raw file.
SAMPLE_ROWS = 10
# Max send-backs before we say so plainly.
MAX_SEND_BACKS = 2
# Exact labels for the file's own total row.
TOTAL_LABELS = {"total", "grand total", "total amount", "kul total", "कुल"}


def _close(a, b):
    # Close enough? Rs 1 or 0.1%, whichever is larger. Rounding only, never a real difference.
    return abs(a - b) <= max(TOL_RUPEES, TOL_PCT / 100.0 * abs(b))


class SawaalAgent:
    # The checker. It never trusts the Analyst's numbers. It recomputes.
    def __init__(self):
        self.rebuilt = None  # the cleaned data, rebuilt from raw + audit log
        self.rebuild_counts = {}

    # The audit log says which spelling became which name. Build the map.
    def _merge_map(self, audit_rows):
        mapping = {"city": {}, "product": {}}
        for entry in audit_rows:
            if entry["what"] == "Merged name spelling":
                col = entry["where"]
                if col in mapping:
                    mapping[col][str(entry["old_value"]).strip()] = entry["new_value"]
        return mapping

    # How many rows did the audit log say were removed or excluded?
    def _audit_counts(self, audit_rows):
        counts = {"duplicates": 0, "no_amount": 0, "total_rows": 0}
        for entry in audit_rows:
            if entry["what"] == "Removed duplicate bills":
                counts["duplicates"] = int(entry["rows_affected"])
            elif entry["what"] == "Excluded rows with no amount":
                counts["no_amount"] = int(entry["rows_affected"])
            elif entry["what"] == "Removed file Total row":
                counts["total_rows"] = int(entry["rows_affected"])
        return counts

    # Rebuild the cleaned data from the RAW file, using ONLY the audit log.
    # This is not Safai's code. It is a fresh, independent rebuild.
    def _rebuild(self, raw, audit_rows):
        column_map, _maybe, _unknown = map_columns(list(raw.columns))
        work = raw.rename(columns={c: r for c, r in column_map.items() if r})
        counts = {"raw_rows": len(work), "total_rows": 0, "total_stated": None,
                  "no_amount": 0, "duplicates": 0}
        # Step 1: the file's own Total row. Not a sale. Kept aside, not counted.
        if "product" in work.columns and "amount" in work.columns:
            labels = work["product"].astype(str).str.strip().str.lower()
            labels = labels.str.replace(r"[^\w\s]", "", regex=True)
            labels = labels.str.replace(r"\s+", " ", regex=True).str.strip()
            is_total = labels.isin(TOTAL_LABELS)
            if is_total.any():
                total_row = work[is_total].iloc[0]
                counts["total_stated"], _note = clean_number(total_row["amount"])
                counts["total_rows"] = int(is_total.sum())
                work = work[~is_total].copy()
        # Step 2: parse dates and numbers, the same way any reader would.
        if "date" in work.columns:
            work["date"] = [parse_date(v)[0] for v in work["date"]]
        for col, parser in [("amount", clean_number), ("unit_price", clean_number),
                            ("cost_price", clean_number), ("quantity", clean_quantity)]:
            if col in work.columns:
                work[col] = [parser(v)[0] for v in work[col]]
        # Step 3: rows with no amount are excluded, never filled with 0.
        if "amount" in work.columns:
            bad = work["amount"].isna()
            counts["no_amount"] = int(bad.sum())
            work = work[~bad].copy()
        # Step 4: apply the audit log's name merges. Nothing else is merged.
        mapping = self._merge_map(audit_rows)
        for col in ["city", "product"]:
            if col in work.columns:
                col_map = mapping[col]
                work[col] = [col_map.get(str(v).strip(), str(v).strip())
                             for v in work[col]]
        # Step 5: blank city goes in the Unknown bucket.
        if "city" in work.columns:
            blank = (work["city"].astype(str).str.strip() == "")
            work.loc[blank, "city"] = "Unknown"
        if "product" in work.columns:
            blank = (work["product"].astype(str).str.strip() == "")
            work.loc[blank, "product"] = "Unknown"
        # Step 6: remove exact duplicate bills, count them.
        key_cols = [c for c in ["bill_no", "date", "product", "amount"]
                    if c in work.columns]
        if "bill_no" in key_cols and len(key_cols) >= 3:
            before = len(work)
            if True:
                has_bill = work["bill_no"].astype(str).str.strip() != ""
                work = pd.concat([
                    work[has_bill].drop_duplicates(subset=key_cols, keep="first"),
                    work[~has_bill],
                ]).sort_index()
            counts["duplicates"] = before - len(work)
        counts["rows_out"] = len(work)
        return work.reset_index(drop=True), counts

    # Totals, recomputed from scratch. Exact arithmetic.
    def _totals(self, frame):
        grand = float(frame["amount"].sum())
        by_city = frame.groupby("city")["amount"].sum().to_dict()
        by_product = frame.groupby("product")["amount"].sum().to_dict()
        dated = frame[frame["date"].notna()]
        no_date_amount = float(frame[frame["date"].isna()]["amount"].sum())
        by_month = {}
        if len(dated):
            months = dated["date"].apply(lambda d: f"{d.year}-{d.month:02d}")
            by_month = dated.groupby(months)["amount"].sum().to_dict()
        return {"grand": grand, "by_city": by_city, "by_product": by_product,
                "by_month": by_month, "no_date_amount": no_date_amount}

    # Compare two dicts of numbers. Returns (ok, detail, note).
    def _compare_dicts(self, label, analyst_dict, my_dict):
        keys = sorted(set(analyst_dict) | set(my_dict))
        bad = []
        for key in keys:
            a = analyst_dict.get(key)
            m = my_dict.get(key)
            if a is None or m is None or not _close(float(a), float(m)):
                bad.append((key, a, m))
        if not bad:
            return True, f"All {len(keys)} {label} totals match.", None
        key, a, m = bad[0]
        detail = (f"{len(bad)} of {len(keys)} {label} totals disagree. "
                  f"First: {key} — analyst "
                  f"{inr(a) if a is not None else 'missing'}, recomputed "
                  f"{inr(m) if m is not None else 'missing'}.")
        if a is not None and m is not None:
            note = (f"Your {label} total for {key} is {inr(a)}. "
                    f"My recomputation says {inr(m)}. "
                    f"Difference: {inr(a - m)}.")
        else:
            note = f"Your {label} total for {key} does not match my recomputation."
        return False, detail, note

    # Trace 10 random cleaned rows back to the raw file.
    # Same 10 rows every time (seeded), so the check is deterministic.
    def _trace_rows(self, cleaned, raw, audit_rows, sample_n=SAMPLE_ROWS):
        mapping = self._merge_map(audit_rows)
        column_map, _m, _u = map_columns(list(raw.columns))
        raw_work = raw.rename(columns={c: r for c, r in column_map.items() if r})
        # Build the raw lookup: bill_no + merged product + amount.
        raw_keys = {}
        products = raw_work.get("product", [""] * len(raw_work))
        amounts = raw_work.get("amount", [None] * len(raw_work))
        bills = raw_work.get("bill_no", [""] * len(raw_work))
        for raw_product, raw_amount, raw_bill in zip(products, amounts, bills):
            label = re.sub(r"[^\w\s]", "", str(raw_product).strip().lower())
            label = " ".join(label.split())
            if label in TOTAL_LABELS:
                continue  # the Total row is not a sale
            amount, _note = clean_number(raw_amount)
            if amount is None:
                continue  # no-amount rows never reached the cleaned file
            product = str(raw_product).strip()
            product = mapping["product"].get(product, product) or "Unknown"
            key = (str(raw_bill).strip(), product, round(amount, 2))
            raw_keys[key] = raw_keys.get(key, 0) + 1
        # Pick 10 cleaned rows at random. Seeded, so always the same 10.
        rng = random.Random(42)
        indices = list(range(len(cleaned)))
        picked = rng.sample(indices, min(sample_n, len(indices)))
        traced, failed = [], []
        for i in picked:
            row = cleaned.iloc[i]
            key = (str(row.get("bill_no", "")).strip(), str(row["product"]),
                   round(float(row["amount"]), 2))
            if raw_keys.get(key, 0) > 0:
                raw_keys[key] -= 1
                traced.append(i)
            else:
                failed.append((row.get("bill_no"), row["product"], row["amount"]))
        return traced, failed

    # amount should equal qty x unit_price. List the rows that disagree.
    def _amount_price_mismatches(self, cleaned):
        if "quantity" not in cleaned.columns or "unit_price" not in cleaned.columns:
            return []
        work = cleaned.dropna(subset=["quantity", "unit_price", "amount"]).copy()
        work["expected"] = work["quantity"] * work["unit_price"]
        bad = work[(work["expected"] != 0)
                   & ((work["amount"] - work["expected"]).abs()
                      > 0.01 * work["expected"].abs())]
        return [{"bill_no": row.get("bill_no"), "product": row["product"],
                 "amount": float(row["amount"]),
                 "expected": float(row["expected"]),
                 "difference": float(row["amount"] - row["expected"])}
                for _, row in bad.iterrows()]

    # Recompute the ABC A-group from scratch: profit per product, ranked.
    def _abc_claim(self, rebuilt):
        if "cost_price" not in rebuilt.columns:
            return None
        work = rebuilt[rebuilt["quantity"].notna()
                       & rebuilt["cost_price"].notna()].copy()
        if not len(work):
            return None
        work["profit_row"] = work["amount"] - work["quantity"] * work["cost_price"]
        table = work.groupby("product")["profit_row"].sum().sort_values(ascending=False)
        total_profit = float(table.sum())
        if total_profit == 0:
            return None
        # A = products that together reach 80% of profit, including the
        # product that crosses 80%. Loss products are never A.
        running, a_profit = 0.0, 0.0
        for _name, profit in table.items():
            if float(profit) <= 0 or running / total_profit * 100 >= 80:
                break
            a_profit += float(profit)
            running += float(profit)
        return {"a_profit": a_profit,
                "a_share": 100 * a_profit / total_profit,
                "top_product": str(table.index[0]),
                "top_profit": float(table.iloc[0]),
                "total_profit": total_profit}

    # One full check. Returns the report: checks, findings, failure notes.
    def verify(self, analyst_result, clean_result, raw_path):
        # Fresh read of the RAW file, not the Analyst's cleaned copy.
        data = read_file(raw_path)
        raw = data["main"]
        cleaned = clean_result["cleaned"]
        audit_rows = clean_result["audit"]
        # Rebuild the cleaned data from raw + audit log. Independent work.
        rebuilt, counts = self._rebuild(raw, audit_rows)
        self.rebuilt = rebuilt
        self.rebuild_counts = counts
        mine = self._totals(rebuilt)
        checks, notes, findings = [], [], []

        # Check 1: grand total, recomputed from raw.
        analyst_grand = float(analyst_result["grand_total"])
        ok = _close(mine["grand"], analyst_grand)
        checks.append({
            "name": "Grand total",
            "passed": ok,
            "detail": f"Analyst {inr(analyst_grand)}, recomputed {inr(mine['grand'])}, "
                      f"difference {inr(analyst_grand - mine['grand'])}"})
        if not ok:
            notes.append(f"Your grand total is {inr(analyst_grand)}. "
                         f"My recomputation says {inr(mine['grand'])}. "
                         f"Difference: {inr(analyst_grand - mine['grand'])}.")

        # Check 2: city totals, one by one.
        analyst_cities = {r["city"]: float(r["sales"])
                          for _, r in analyst_result["city_totals"].iterrows()}
        ok, detail, note = self._compare_dicts("city", analyst_cities, mine["by_city"])
        checks.append({"name": "City totals", "passed": ok, "detail": detail})
        if note:
            notes.append(note)

        # Check 3: product totals, one by one.
        analyst_products = {r["product"]: float(r["sales"])
                            for _, r in analyst_result["product_totals"].iterrows()}
        ok, detail, note = self._compare_dicts("product", analyst_products,
                                               mine["by_product"])
        checks.append({"name": "Product totals", "passed": ok, "detail": detail})
        if note:
            notes.append(note)

        # Check 4: monthly totals, plus the amount of rows with no date.
        analyst_months = {}
        if analyst_result["monthly_totals"] is not None:
            analyst_months = {r["month"]: float(r["sales"]) for _, r in
                              analyst_result["monthly_totals"].iterrows()}
        ok, detail, note = self._compare_dicts("month", analyst_months,
                                               mine["by_month"])
        no_date_ok = _close(float(analyst_result["checks"]["no_date_amount"]),
                            mine["no_date_amount"])
        detail += (f" No-date amount: analyst "
                   f"{inr(analyst_result['checks']['no_date_amount'])}, recomputed "
                   f"{inr(mine['no_date_amount'])}.")
        if not no_date_ok:
            ok = False
            notes.append(f"Your no-date amount is "
                         f"{inr(analyst_result['checks']['no_date_amount'])}. "
                         f"My recomputation says {inr(mine['no_date_amount'])}.")
        checks.append({"name": "Monthly totals", "passed": ok, "detail": detail})
        if note:
            notes.append(note)

        # Check 5: cross-checks — the Analyst's own parts must add up to its whole.
        city_sum = sum(analyst_cities.values())
        product_sum = sum(analyst_products.values())
        month_sum = (sum(analyst_months.values())
                     + float(analyst_result["checks"]["no_date_amount"]))
        cross_ok = (_close(city_sum, analyst_grand)
                    and _close(product_sum, analyst_grand)
                    and _close(month_sum, analyst_grand))
        checks.append({
            "name": "Cross-checks",
            "passed": cross_ok,
            "detail": f"City sums {inr(city_sum)}, product sums {inr(product_sum)}, "
                      f"monthly + no-date sums {inr(month_sum)}, "
                      f"grand total {inr(analyst_grand)}"})
        if not cross_ok:
            notes.append("Your parts do not add up to your grand total. "
                         f"City sums {inr(city_sum)}, product sums {inr(product_sum)}, "
                         f"monthly sums {inr(month_sum)}, grand {inr(analyst_grand)}.")

        # Check 6: row-count equation — cleaned = raw - duplicates - invalid.
        audit_counts = self._audit_counts(audit_rows)
        expected = (counts["raw_rows"] - counts["duplicates"]
                    - counts["no_amount"] - counts["total_rows"])
        count_match = (counts["duplicates"] == audit_counts["duplicates"]
                       and counts["no_amount"] == audit_counts["no_amount"]
                       and counts["total_rows"] == audit_counts["total_rows"])
        row_ok = (len(cleaned) == expected and len(rebuilt) == expected
                  and count_match)
        checks.append({
            "name": "Row count",
            "passed": row_ok,
            "detail": f"Raw {counts['raw_rows']} rows − {counts['duplicates']} "
                      f"duplicates − {counts['no_amount']} no-amount − "
                      f"{counts['total_rows']} Total row = {expected}. "
                      f"Cleaned file has {len(cleaned)} rows, rebuilt file has "
                      f"{len(rebuilt)} rows. Audit log agrees: "
                      f"{'yes' if count_match else 'NO'}"})
        if not row_ok:
            notes.append(f"Row count does not add up: raw {counts['raw_rows']} rows "
                         f"− {counts['duplicates']} duplicates − "
                         f"{counts['no_amount']} no-amount − "
                         f"{counts['total_rows']} Total row = {expected}, but the "
                         f"cleaned file has {len(cleaned)} rows.")

        # Check 7: sample rows — 10 cleaned rows traced back to the raw file.
        traced, failed = self._trace_rows(cleaned, raw, audit_rows)
        sample_ok = len(failed) == 0
        detail = (f"{len(traced)} of {len(traced) + len(failed)} sampled rows "
                  f"traced back to the raw file.")
        if failed:
            detail += " Not traced: " + ", ".join(
                f"{b} {p} {inr(a)}" for b, p, a in failed[:3])
        checks.append({"name": "Sample rows", "passed": sample_ok, "detail": detail})
        if failed:
            notes.append(f"{len(failed)} sampled rows could not be traced back to "
                         "the raw file. See the sample check for the rows.")

        # Check 8: the Analyst's key claim — the ABC A-group, recomputed.
        claim = self._abc_claim(rebuilt)
        if claim is None or analyst_result["abc_table"] is None:
            checks.append({"name": "ABC claim", "passed": True,
                           "detail": "Skipped — no cost price in the file, "
                                     "so there is no ABC claim to check."})
        else:
            a_group = analyst_result["abc_groups"][0]
            profit_ok = _close(claim["a_profit"], float(a_group["profit"]))
            share_ok = abs(claim["a_share"] - float(a_group["profit_share"])) <= 0.1
            claim_ok = profit_ok and share_ok
            checks.append({
                "name": "ABC claim",
                "passed": claim_ok,
                "detail": f"A-group profit: analyst {inr(a_group['profit'])} "
                          f"({a_group['profit_share']:.1f}%), recomputed "
                          f"{inr(claim['a_profit'])} ({claim['a_share']:.1f}%). "
                          f"Top product: {claim['top_product']} "
                          f"({inr(claim['top_profit'])} profit)."})
            if not claim_ok:
                notes.append(f"Your A-group claim is wrong: you say "
                             f"{inr(a_group['profit'])} "
                             f"({a_group['profit_share']:.1f}%). My recomputation "
                             f"says {inr(claim['a_profit'])} "
                             f"({claim['a_share']:.1f}%).")

        # Check 9: total profit and margin, recomputed on cost-known rows.
        if claim is None:
            checks.append({"name": "Profit and margin", "passed": True,
                           "detail": "Skipped — no cost price in the file."})
        else:
            profit_ok = _close(claim["total_profit"],
                               float(analyst_result["total_profit"]))
            sales_known = float(analyst_result.get("sales_with_cost") or 0)
            my_margin = (100 * claim["total_profit"] / sales_known
                         if sales_known > 0 else 0.0)
            margin_ok = abs(my_margin
                            - float(analyst_result["margin_pct"])) <= 0.1
            checks.append({
                "name": "Profit and margin",
                "passed": profit_ok and margin_ok,
                "detail": f"Profit: analyst "
                          f"{inr(analyst_result['total_profit'])}, recomputed "
                          f"{inr(claim['total_profit'])}. Margin: analyst "
                          f"{float(analyst_result['margin_pct']):.1f}%, "
                          f"recomputed {my_margin:.1f}% on cost-known sales "
                          f"{inr(sales_known)}."})
            if not (profit_ok and margin_ok):
                notes.append(
                    f"Your profit/margin is wrong: you say "
                    f"{inr(analyst_result['total_profit'])} "
                    f"({float(analyst_result['margin_pct']):.1f}%). My "
                    f"recomputation says {inr(claim['total_profit'])} "
                    f"({my_margin:.1f}%).")

        # Check 10: headline insights — returns, gross, average bill,
        # top-city share — recomputed from the rebuilt raw data.
        ins = analyst_result.get("insights") or {}
        neg = rebuilt[rebuilt["amount"] < 0]
        my_returns = float(-neg["amount"].sum()) if len(neg) else 0.0
        my_gross = float(rebuilt.loc[rebuilt["amount"] > 0, "amount"].sum())
        bills = 0
        if "bill_no" in rebuilt.columns:
            vals = rebuilt["bill_no"].astype(str).str.strip()
            bills = int(vals[vals != ""].nunique())
        my_avg = mine["grand"] / bills if bills else None
        headline_ok = (
            _close(my_returns, float(ins.get("returns_rupees") or 0))
            and _close(my_gross, float(ins.get("gross_sales") or 0))
            and bills == int(ins.get("bills") or 0)
            and ((my_avg is None and ins.get("avg_bill") is None)
                 or (my_avg is not None and ins.get("avg_bill") is not None
                     and _close(my_avg, float(ins["avg_bill"])))))
        checks.append({
            "name": "Headline insights", "passed": headline_ok,
            "detail": f"Returns {inr(my_returns)} on {len(neg)} rows, "
                      f"gross sales {inr(my_gross)}, {bills} bills, "
                      f"average bill {inr(my_avg) if my_avg else 'unknown'} "
                      "— recomputed from raw."})
        if not headline_ok:
            notes.append("Your headline insights (returns/gross/bills/"
                         "average bill) do not match my recomputation.")

        # Finding 1: the file's own Total row — caught, not trusted.
        if counts["total_stated"] is not None:
            diff = counts["total_stated"] - mine["grand"]
            if abs(diff) > max(TOL_RUPEES, TOL_PCT / 100.0 * abs(mine["grand"])):
                findings.append(
                    f"CAUGHT: the file's own Total row says {inr(counts['total_stated'])}, "
                    f"but the real total is {inr(mine['grand'])}. "
                    f"Difference: {inr(diff)} — the file's Total row is wrong. "
                    "Do not use it.")
            else:
                findings.append(
                    f"The file's Total row says {inr(counts['total_stated'])} and "
                    "matches the recomputed total.")

        # Finding 2: amount vs qty x unit_price — list the rows that disagree.
        bad = self._amount_price_mismatches(cleaned)
        if bad:
            lines = ", ".join(
                f"{b['bill_no']} {b['product']}: amount {inr(b['amount'])}, "
                f"qty x price {inr(b['expected'])}" for b in bad[:5])
            findings.append(f"Amount does not match qty x price on {len(bad)} rows: "
                            f"{lines}")
        else:
            findings.append("Amount vs qty x price: 0 rows disagree — all amounts match.")

        verified = all(c["passed"] for c in checks)
        return {
            "checks": checks,
            "findings": findings,
            "failure_notes": notes,
            "verified": verified,
            "stamp": "Verified ✓" if verified else None,
            "recomputed_total": mine["grand"],
            "file_total": counts["total_stated"],
            "rounds": 1,
        }

    # The Checker loop: check, send back, re-check. Max 2 send-backs.
    def verify_with_loop(self, analyst_result, clean_result, raw_path, fixer=None):
        # fixer(report) returns a corrected Analyst result, or None.
        current = analyst_result
        report = None
        for round_no in range(1, MAX_SEND_BACKS + 2):
            report = self.verify(current, clean_result, raw_path)
            report["rounds"] = round_no
            if report["verified"]:
                return report
            if fixer is None or round_no == MAX_SEND_BACKS + 1:
                break
            fixed = fixer(report)
            if fixed is None:
                break
            current = fixed
        # Still failing. Say so plainly, instead of pretending everything is fine.
        failing = [c["name"] for c in report["checks"] if not c["passed"]]
        if report["rounds"] == MAX_SEND_BACKS + 1:
            report["plain_failure"] = (
                f"After 2 rounds of send-back, {len(failing)} checks still failing "
                f"— see list: {', '.join(failing)}.")
        else:
            report["plain_failure"] = ("Send back to Hisaab — the numbers do not "
                                       "match. See failure notes.")
        return report


# Run the checker on a file from the command line.
if __name__ == "__main__":
    import sys
    from agents.analyst import HisaabAgent
    from agents.cleaner import SafaiAgent

    path = sys.argv[1]
    data = read_file(path)
    clean_result = SafaiAgent().clean(data["main"])
    stock = None
    for name, sheet in data["sheets"].items():
        if "stock" in name.lower():
            stock = sheet
    analysis = HisaabAgent().analyse(clean_result["cleaned"], stock)
    report = SawaalAgent().verify(analysis, clean_result, path)
    for check in report["checks"]:
        mark = "PASS" if check["passed"] else "FAIL"
        print(f"[{mark}] {check['name']}: {check['detail']}")
    print("Findings:")
    for finding in report["findings"]:
        print(f"  - {finding}")
    if report["failure_notes"]:
        print("Failure notes:")
        for note in report["failure_notes"]:
            print(f"  - {note}")
    print(report["stamp"] or "Not verified — send back to Hisaab.")
