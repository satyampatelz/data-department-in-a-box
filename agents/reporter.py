# Batao Agent: writes the Excel report and the one-page summary, Hindi + English.
import io
import os
import re
import sys

# Let this file run on its own: python agents/reporter.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from agents.analyst import inr

# The Gemini model to use, if the owner has a free API key. Checked Nov 2026:
# the current SDK is google-genai, and gemini-2.5-flash is the stable free-tier model.
GEMINI_MODEL = "gemini-2.5-flash"

# The last line of every report, in both languages.
FINAL_LINE_HI = "Aakhri faisla aapka hai — ye ek salah hai, guarantee nahi."
FINAL_LINE_EN = "The final decision is yours — this is advice, not a guarantee."
# The privacy line, in both languages.
PRIVACY_HI = "Aapki file aapke laptop se bahar nahi jati."
PRIVACY_EN = "Your file never leaves your laptop."


def _excel_value(value):
    # Clean one value before writing it to Excel.
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    # numpy numbers become plain Python numbers, so Excel reads them.
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            pass
    return value


def _short_date(day):
    # 1 Aug 2026, not 01 Aug 2026. Simple to read.
    return f"{day.day} {day.strftime('%b %Y')}"


class BataoAgent:
    # The reporter. It only writes words and Excel — it never computes a number
    # with the LLM, and it never invents a number.
    def __init__(self, use_llm=True):
        # use_llm=False is the no-LLM mode: templates only, fully offline.
        self.use_llm = use_llm

    # Collect the facts the summaries need, from the other three agents.
    def _facts(self, clean_result, analysis, check_report, pairs=None):
        clean = clean_result["cleaned"]
        profile = clean_result["profile"]
        facts = {}
        facts["pairs"] = pairs or []
        facts["rows_in"] = int(profile["rows_in"])
        facts["rows_out"] = int(profile["rows_out"])
        facts["duplicates"] = int(profile["duplicates_removed"])
        facts["no_amount"] = int(profile["missing_amount_excluded"])
        # The period the file covers, from the cleaned dates.
        facts["period_hi"] = ""
        facts["period_en"] = ""
        if "date" in clean.columns:
            dates = pd.to_datetime(clean["date"], errors="coerce").dropna()
            if len(dates):
                # A couple of far-out dates (ambiguous DD/MM reads) must
                # not stretch the stated period. Main period = the
                # months holding at least 5% of dated rows each side.
                months = dates.dt.to_period("M")
                counts = months.value_counts().sort_index()
                main_months = counts[counts >= max(2, 0.05 * len(dates))]
                if len(main_months):
                    lo, hi = main_months.index.min(), main_months.index.max()
                    inside = dates[(months >= lo) & (months <= hi)]
                    outside = int(len(dates) - len(inside))
                    first, last = inside.min().date(), inside.max().date()
                    facts["outside_period_rows"] = outside
                else:
                    first, last = dates.min().date(), dates.max().date()
                    facts["outside_period_rows"] = 0
                facts["period_hi"] = (f"{_short_date(first)} se "
                                      f"{_short_date(last)} tak")
                facts["period_en"] = (f"{_short_date(first)} to "
                                      f"{_short_date(last)}")
        facts["grand"] = inr(analysis["grand_total"])
        facts["profit"] = inr(analysis["total_profit"])
        facts["margin"] = f"{analysis['margin_pct']:.1f}%"
        top_city = analysis["city_totals"].loc[
            analysis["city_totals"]["sales"].idxmax()]
        facts["top_city"] = str(top_city["city"])
        facts["top_city_sales"] = inr(top_city["sales"])
        top_product = analysis["product_totals"].loc[
            analysis["product_totals"]["sales"].idxmax()]
        facts["top_product"] = str(top_product["product"])
        facts["top_product_sales"] = inr(top_product["sales"])
        # ABC, only if the file has a cost price. Without cost there is no profit.
        facts["has_cost"] = analysis["abc_table"] is not None
        if facts["has_cost"]:
            group_a = analysis["abc_groups"][0]
            facts["abc_products"] = int(group_a["products"])
            facts["abc_share"] = f"{group_a['profit_share']:.0f}%"
            facts["abc_profit"] = inr(group_a["profit"])
        facts["dead_rupees"] = inr(analysis["dead_stock_rupees"])
        facts["dead_names"] = ""
        if analysis["dead_stock"] is not None and len(analysis["dead_stock"]):
            facts["dead_names"] = ", ".join(
                f"{r['product']} ({r['city']})"
                for _, r in analysis["dead_stock"].iterrows())
        insights = analysis.get("insights") or {}
        facts["avg_bill"] = (inr(insights["avg_bill"])
                             if insights.get("avg_bill") else "")
        facts["bills"] = insights.get("bills") or 0
        facts["trend_pct"] = insights.get("trend_pct")
        facts["loss_products"] = insights.get("loss_products") or []
        facts["profit_coverage_pct"] = analysis.get("profit_coverage_pct")
        facts["returns_count"] = insights.get("returns_count") or 0
        facts["returns_rupees"] = inr(insights.get("returns_rupees") or 0)
        facts["gross_sales"] = inr(insights.get("gross_sales") or 0)
        facts["price_changes"] = insights.get("price_changes") or []
        # What the Checker said, if it ran.
        facts["check_report"] = check_report
        return facts

    # The Hindi summary, from a fixed template. Numbers come from the code.
    def _summary_hindi_template(self, facts, decision_lines):
        lines = ["Dukaan ka hisaab" + (f" — {facts['period_hi']}"
                                       if facts["period_hi"] else "")]
        if facts["has_cost"]:
            lines.append(f"Kul sales: {facts['grand']} | "
                         f"Kul profit: {facts['profit']} | "
                         f"Margin: {facts['margin']}")
        else:
            lines.append(f"Kul sales: {facts['grand']} | Profit: cost price "
                         "file me nahi hai, isliye profit nahi ginna gaya")
        if facts.get("returns_count"):
            lines.append(f"Returns: {facts['returns_count']} rows me "
                         f"{facts['returns_rupees']} wapas gaya. "
                         f"Returns se pehle kul sales {facts['gross_sales']} thi.")
        if facts.get("outside_period_rows"):
            lines.append(f"{facts['outside_period_rows']} rows ki date is "
                         "period se bahar hai — date check kar lena, "
                         "total me wo bhi ginni gayi hain.")
        lines.append(f"{facts['rows_in']} rows aayi, {facts['rows_out']} saaf hui. "
                     f"{facts['duplicates']} duplicate bills hataye, "
                     f"{facts['no_amount']} rows me amount nahi tha.")
        lines.append(f"Sabse zyada sales {facts['top_city']} me hui "
                     f"({facts['top_city_sales']}). Sabse zyada bikne wala product "
                     f"{facts['top_product']} ({facts['top_product_sales']}).")
        if facts["has_cost"]:
            lines.append(f"{facts['abc_products']} products "
                         f"{facts['abc_share']} profit dete hain "
                         f"({facts['abc_profit']}).")
        if facts.get("avg_bill"):
            lines.append(f"Ek bill ka average {facts['avg_bill']} hai "
                         f"({facts['bills']} bills).")
        if facts.get("trend_pct") is not None:
            direction = "badhi" if facts["trend_pct"] >= 0 else "ghati"
            lines.append(f"Pichhle mahine se sales "
                         f"{abs(facts['trend_pct']):.0f}% {direction} hai.")
        if facts.get("loss_products"):
            names = ", ".join(
                f"{p['product']} ({inr(p['profit'])})"
                for p in facts["loss_products"][:3])
            lines.append(f"Ghaate me bik raha hai: {names}. "
                         "Daam ya cost check karo.")
        for pc in facts.get("price_changes", [])[:2]:
            lines.append(f"Daam badla: {pc['product']} ka average daam "
                         f"{inr(pc['price_before'])} se {inr(pc['price_after'])} "
                         f"({pc['change_pct']:+.0f}%, {pc['rows_before']}+"
                         f"{pc['rows_after']} rows par).")
        coverage = facts.get("profit_coverage_pct")
        if coverage is not None and coverage < 99.5:
            lines.append(f"Profit sirf {coverage:.0f}% sales par ginna gaya "
                         "hai, baaki rows me cost nahi tha.")
        if facts["dead_names"]:
            lines.append(f"Dead stock: {facts['dead_rupees']} ka stock pada hai "
                         "jo bik nahi raha.")
        if facts["pairs"]:
            lines.append("Saath me bikta hai:")
            for pair in facts["pairs"]:
                lines.append(f"- {pair['decision']}")
        check = facts["check_report"]
        if check is None:
            lines.append("Sawaal Agent ne abhi check nahi kiya.")
        elif check["verified"]:
            lines.append("Sawaal Agent ne sab numbers dobara gine — Verified ✓.")
        else:
            lines.append("Sawaal Agent ko kuchh numbers me gadbad mili — "
                         "details Audit Log me hain.")
        if check is not None and check.get("file_total") is not None:
            lines.append(f"File ka Total {inr(check['file_total'])} galat tha, "
                         f"asli total {inr(check['recomputed_total'])} hai.")
        lines.append("Faisle — kya karna hai:")
        for i, line in enumerate(decision_lines, start=1):
            lines.append(f"{i}. {line}")
        lines.append(FINAL_LINE_HI)
        lines.append(PRIVACY_HI)
        return "\n".join(lines)

    # The English summary, from a fixed template. Same numbers as the Hindi one.
    def _summary_english_template(self, facts, decision_lines_en):
        lines = ["Your shop report" + (f" — {facts['period_en']}"
                                       if facts["period_en"] else "")]
        if facts["has_cost"]:
            lines.append(f"Total sales: {facts['grand']} | "
                         f"Total profit: {facts['profit']} | "
                         f"Margin: {facts['margin']}")
        else:
            lines.append(f"Total sales: {facts['grand']} | Profit: no cost "
                         "price in the file, so profit was not counted")
        if facts.get("returns_count"):
            lines.append(f"Returns: {facts['returns_rupees']} came back on "
                         f"{facts['returns_count']} rows. Sales before "
                         f"returns were {facts['gross_sales']}.")
        if facts.get("outside_period_rows"):
            lines.append(f"{facts['outside_period_rows']} rows are dated "
                         "outside this period — check those dates; they "
                         "are included in the total.")
        lines.append(f"{facts['rows_in']} rows came in, {facts['rows_out']} "
                     f"cleaned. {facts['duplicates']} duplicate bills removed, "
                     f"{facts['no_amount']} rows had no amount.")
        lines.append(f"Highest sales in {facts['top_city']} "
                     f"({facts['top_city_sales']}). Best-selling product: "
                     f"{facts['top_product']} ({facts['top_product_sales']}).")
        if facts["has_cost"]:
            lines.append(f"{facts['abc_products']} products give "
                         f"{facts['abc_share']} of the profit "
                         f"({facts['abc_profit']}).")
        if facts.get("avg_bill"):
            lines.append(f"Average bill is {facts['avg_bill']} "
                         f"({facts['bills']} bills).")
        if facts.get("trend_pct") is not None:
            direction = "up" if facts["trend_pct"] >= 0 else "down"
            lines.append(f"Sales are {direction} "
                         f"{abs(facts['trend_pct']):.0f}% from last month.")
        if facts.get("loss_products"):
            names = ", ".join(
                f"{p['product']} ({inr(p['profit'])})"
                for p in facts["loss_products"][:3])
            lines.append(f"Selling at a loss: {names}. "
                         "Check the price or the cost.")
        for pc in facts.get("price_changes", [])[:2]:
            lines.append(f"Price change: {pc['product']} average price "
                         f"{inr(pc['price_before'])} to {inr(pc['price_after'])} "
                         f"({pc['change_pct']:+.0f}%, on {pc['rows_before']}+"
                         f"{pc['rows_after']} rows).")
        coverage = facts.get("profit_coverage_pct")
        if coverage is not None and coverage < 99.5:
            lines.append(f"Profit was counted on only {coverage:.0f}% of "
                         "sales; the rest had no cost price.")
        if facts["dead_names"]:
            lines.append(f"Dead stock: {facts['dead_rupees']} of stock is lying "
                         "unsold.")
        if facts["pairs"]:
            lines.append("Bought together:")
            for pair in facts["pairs"]:
                lines.append(f"- {pair.get('decision_en', pair['decision'])}")
        check = facts["check_report"]
        if check is None:
            lines.append("The Checker has not run yet.")
        elif check["verified"]:
            lines.append("The Checker counted all numbers again — Verified ✓.")
        else:
            lines.append("The Checker found problems in some numbers — "
                         "see the Audit Log for details.")
        if check is not None and check.get("file_total") is not None:
            lines.append(f"The file's Total row said {inr(check['file_total'])}, "
                         f"but the real total is {inr(check['recomputed_total'])}.")
        lines.append("Decisions — what to do:")
        for i, line in enumerate(decision_lines_en, start=1):
            lines.append(f"{i}. {line}")
        lines.append(FINAL_LINE_EN)
        lines.append(PRIVACY_EN)
        return "\n".join(lines)

    # The same 3 decision lines as Hisaab, but in English. Same data, same rupees.
    def _decision_lines_english(self, analysis):
        if analysis["abc_table"] is None:
            top = analysis["product_totals"].sort_values(
                "sales", ascending=False)
            if len(top) and analysis["grand_total"]:
                first = top.iloc[0]
                return [f"{first['product']} sells the most "
                        f"({inr(first['sales'])}, "
                        f"{100 * float(first['sales']) / analysis['grand_total']:.0f}% "
                        "of sales). Add a cost price column to count "
                        "profit — without cost, no profit was guessed."]
            return []
        lines = []
        # Line 1: ABC — the products that give most of the profit.
        group_a = analysis["abc_groups"][0]
        names = analysis["abc_table"][
            analysis["abc_table"]["group"] == "A"]["product"].tolist()
        shown = ", ".join(names[:3])
        if len(names) > 3:
            shown += f" and {len(names) - 3} more"
        lines.append(f"{shown} — these {group_a['products']} products give "
                     f"{group_a['profit_share']:.0f}% of your profit "
                     f"({inr(group_a['profit'])}). "
                     "Never let them run out of stock.")
        # Line 2: dead stock — money stuck on the shelf.
        dead = analysis["dead_stock"]
        if dead is not None and len(dead):
            names = ", ".join(f"{r['product']} ({r['city']})"
                              for _, r in dead.iterrows())
            lines.append(f"{inr(analysis['dead_stock_rupees'])} of stock is lying "
                         f"unsold — {names}. Sell it at 20% discount and get "
                         "your money back.")
        # Line 3: reorder — the first product that runs out.
        reorder = analysis["reorder"]
        if reorder is not None:
            urgent = reorder[reorder["status"] == "order now"]
            if len(urgent):
                first = urgent.iloc[0]
                lines.append(f"{first['product']} in {first['city']} is out of "
                             f"stock — order {int(first['order_qty'])} now, or lose "
                             f"{inr(first['lost_per_day'])} of sales every day.")
        return lines[:3]

    # Ask Gemini to word the summary better. It only writes words, never numbers.
    # Returns the rewritten text, or None if anything goes wrong.
    def _llm_rewrite(self, text, language):
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            return None, "no API key — using templates"
        try:
            from google import genai
            from google.genai import types
        except ImportError:
            return None, "google-genai package is not installed — using templates"
        prompt = (f"Rewrite the shop report below in simple {language}. "
                  "Keep EVERY number exactly the same — do not change, round, "
                  "or invent any number. Keep the decision lines and the last "
                  "two lines exactly as they are. Return only the rewritten "
                  "report, nothing else.\n\n" + text)
        try:
            client = genai.Client(api_key=key)
            answer = client.models.generate_content(
                model=GEMINI_MODEL, contents=prompt,
                config=types.GenerateContentConfig(temperature=0.2))
            return answer.text.strip(), None
        except Exception as error:
            return None, f"Gemini call failed ({error}) — using templates"

    # Check the LLM did not change a number or drop a line. If it did, reject it.
    def _numbers_ok(self, template, rewritten, final_line, privacy_line):
        # Every rupee amount in the template must still be there.
        for amount in re.findall(r"₹[\d,]+", template):
            if amount not in rewritten:
                return False
        # Every percentage must still be there.
        for pct in re.findall(r"\d+(?:\.\d+)?%", template):
            if pct not in rewritten:
                return False
        # The last two lines must be word for word the same.
        if final_line not in rewritten or privacy_line not in rewritten:
            return False
        return True

    # Build both summaries. Templates first, LLM only as a wording upgrade.
    def build_summary(self, clean_result, analysis, check_report=None,
                      pairs=None):
        facts = self._facts(clean_result, analysis, check_report, pairs)
        hindi = self._summary_hindi_template(facts, analysis["decision_lines"])
        english = self._summary_english_template(
            facts, self._decision_lines_english(analysis))
        used_llm = False
        notes = []
        if self.use_llm:
            rewritten, error = self._llm_rewrite(hindi, "Hindi")
            if rewritten and self._numbers_ok(hindi, rewritten,
                                              FINAL_LINE_HI, PRIVACY_HI):
                hindi = rewritten
                used_llm = True
            else:
                notes.append(error or "LLM changed a number — using templates")
            rewritten, error = self._llm_rewrite(english, "English")
            if rewritten and self._numbers_ok(english, rewritten,
                                              FINAL_LINE_EN, PRIVACY_EN):
                english = rewritten
                used_llm = True
            else:
                notes.append(error or "LLM changed a number — using templates")
        return {"hindi": hindi, "english": english,
                "used_llm": used_llm, "llm_notes": notes}

    # The Clean Data sheet: the cleaned rows, with filters on.
    # Two helper columns are live formulas: Month (from the date) and Profit.
    def _sheet_clean_data(self, wb, clean):
        from openpyxl.utils import get_column_letter
        ws = wb.create_sheet("Clean Data")
        cols = list(clean.columns)
        has_date = "date" in cols
        has_cost = ("cost_price" in cols and "quantity" in cols
                    and "amount" in cols)
        headers = list(cols)
        if has_date:
            headers.append("Month")
        if has_cost:
            headers.append("Profit (₹)")
        ws.append(headers)
        from openpyxl.styles import Font as _Font, PatternFill as _Fill
        for cell in ws[1]:
            cell.font = _Font(bold=True, color="FFFFFF")
            cell.fill = _Fill("solid", fgColor="0D5C46")
        letter = {name: get_column_letter(i + 1)
                  for i, name in enumerate(cols)}
        month_col = len(cols) + 1 if has_date else None
        profit_col = len(cols) + (2 if has_date else 1) if has_cost else None
        for row_no, (_, row) in enumerate(clean.iterrows(), start=2):
            values = [_excel_value(row[c]) for c in cols]
            if has_date:
                d = letter["date"]
                values.append(f'=IF({d}{row_no}="","",TEXT({d}{row_no},"yyyy-mm"))')
            if has_cost:
                a, q, c = letter["amount"], letter["quantity"], letter["cost_price"]
                values.append(f'=IF(OR({a}{row_no}="",{q}{row_no}="",{c}{row_no}=""),'
                              f'"",{a}{row_no}-{q}{row_no}*{c}{row_no})')
            ws.append(values)
        ws.auto_filter.ref = ws.dimensions
        ws.freeze_panes = "A2"
        # Money columns show Indian rupees, dates show as dates.
        for name in ["amount", "unit_price", "cost_price"]:
            if name in letter:
                for cell in ws[letter[name]][1:]:
                    cell.number_format = "#,##0"
        if "date" in letter:
            for cell in ws[letter["date"]][1:]:
                cell.number_format = "yyyy-mm-dd"
        if profit_col:
            for cell in ws[get_column_letter(profit_col)][1:]:
                cell.number_format = "#,##0"
        for col in range(1, ws.max_column + 1):
            ws.column_dimensions[get_column_letter(col)].width = 16
        return {"amount": letter.get("amount"), "city": letter.get("city"),
                "product": letter.get("product"),
                "month": get_column_letter(month_col) if month_col else None,
                "profit": get_column_letter(profit_col) if profit_col else None,
                "last_row": ws.max_row}

    # The Dashboard sheet: headline numbers as LIVE formulas, never hard-coded.
    def _sheet_dashboard(self, wb, clean, analysis, check_report, cols):
        from openpyxl.formatting.rule import FormulaRule
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
        ws = wb.create_sheet("Dashboard")
        ws.merge_cells("A1:F1")
        ws["A1"] = "Data Department in a Box — Dashboard"
        ws["A1"].font = Font(bold=True, size=16, color="FFFFFF")
        ws["A1"].fill = PatternFill("solid", fgColor="083F30")
        ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[1].height = 30
        ws.merge_cells("A2:F2")
        ws["A2"] = ("Every headline number is a live Excel formula on the "
                    "Clean Data sheet — change a value there and this "
                    "page updates. Checked by the Sawaal Agent.")
        ws["A2"].font = Font(size=10, italic=True, color="5C665F")
        data = "'Clean Data'"
        last = cols["last_row"]
        amount = f"{data}!{cols['amount']}2:{cols['amount']}{last}"
        # Headline numbers: formulas, so they update if the owner changes a value.
        ws["A3"] = "Grand total (sales)"
        ws["B3"] = f"=SUM({amount})"
        ws["B3"].number_format = "#,##0"
        row = 4
        if cols["profit"]:
            profit = f"{data}!{cols['profit']}2:{cols['profit']}{last}"
            ws["A4"] = "Total profit"
            ws["B4"] = f"=SUM({profit})"
            ws["B4"].number_format = "#,##0"
            ws["A5"] = "Margin %"
            ws["B5"] = (f'=IF(SUMPRODUCT(({amount})*({profit}>""))=0,"",'
                        f'B4/SUMPRODUCT(({amount})*({profit}>"")))')
            ws["B5"].number_format = "0.0%"
            row = 6
        ws[f"A{row}"] = "Rows cleaned"
        ws[f"B{row}"] = f"=ROWS({data}!A2:A{last})"
        row += 1
        ws[f"A{row}"] = "Checker"
        if check_report is None:
            ws[f"B{row}"] = "Not run yet"
        elif check_report["verified"]:
            ws[f"B{row}"] = "Verified ✓"
        else:
            ws[f"B{row}"] = "Not verified — see Audit Log"
        thin = Side(style="thin", color="E3DDCF")
        for r in range(3, row):
            ws[f"A{r}"].font = Font(bold=True, color="083F30")
            ws[f"B{r}"].font = Font(bold=True, size=12, color="0D5C46")
            for col in ("A", "B"):
                ws[f"{col}{r}"].border = Border(bottom=thin)
                ws[f"{col}{r}"].fill = PatternFill("solid", fgColor="F6F4EE")
        thin = Side(style="thin", color="E3DDCF")
        for r in range(3, row):
            ws[f"A{r}"].font = Font(bold=True, color="083F30")
            ws[f"B{r}"].font = Font(bold=True, size=12, color="0D5C46")
            for col in ("A", "B"):
                ws[f"{col}{r}"].border = Border(bottom=thin)
                ws[f"{col}{r}"].fill = PatternFill("solid", fgColor="F6F4EE")
        row += 2
        # Sales by city, as SUMIF formulas on the Clean Data sheet.
        ws[f"A{row}"] = "Sales by city"
        ws[f"A{row}"].font = Font(bold=True, size=12, color="0D5C46")
        row += 1
        city_col = f"{data}!{cols['city']}2:{cols['city']}{last}"
        for _, city_row in analysis["city_totals"].iterrows():
            ws[f"A{row}"] = str(city_row["city"])
            ws[f"B{row}"] = (f"=SUMIF({city_col},A{row},{amount})")
            ws[f"B{row}"].number_format = "#,##0"
            row += 1
        row += 1
        # Sales by month, as SUMIF formulas on the Month helper column.
        month_rows = []
        if cols["month"] and analysis["monthly_totals"] is not None:
            ws[f"A{row}"] = "Sales by month"
            ws[f"A{row}"].font = Font(bold=True, size=12, color="0D5C46")
            row += 1
            month_col = f"{data}!{cols['month']}2:{cols['month']}{last}"
            for _, month_row in analysis["monthly_totals"].iterrows():
                ws[f"A{row}"] = str(month_row["month"])
                ws[f"B{row}"] = f"=SUMIF({month_col},A{row},{amount})"
                ws[f"B{row}"].number_format = "#,##0"
                month_rows.append(row)
                row += 1
            # Red if a month dropped more than 20% from the month before.
            red = PatternFill(start_color="FFC7CE", end_color="FFC7CE",
                              fill_type="solid")
            for r in month_rows[1:]:
                ws.conditional_formatting.add(
                    f"B{r}", FormulaRule(formula=[f"$B{r}<0.8*$B{r-1}"],
                                         fill=red))
            row += 1
        # Top 10 products, as SUMIF formulas on the Clean Data sheet.
        ws[f"A{row}"] = "Top 10 products by sales"
        ws[f"A{row}"].font = Font(bold=True, size=12, color="0D5C46")
        row += 1
        product_col = f"{data}!{cols['product']}2:{cols['product']}{last}"
        top = analysis["product_totals"].sort_values(
            "sales", ascending=False).head(10)
        for _, product_row in top.iterrows():
            ws[f"A{row}"] = str(product_row["product"])
            ws[f"B{row}"] = f"=SUMIF({product_col},A{row},{amount})"
            ws[f"B{row}"].number_format = "#,##0"
            row += 1
        ws.column_dimensions["A"].width = 28
        ws.column_dimensions["B"].width = 18
        return ws, row + 1

    # The charts, as static images (matplotlib), each with a Hindi caption.
    def _add_charts(self, ws, start_row, analysis):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from openpyxl.drawing.image import Image as XLImage

        def _png(fig):
            # Save one chart to memory, return the bytes.
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=120, bbox_inches="tight")
            plt.close(fig)
            buf.seek(0)
            return buf

        row = start_row
        # Monthly sales, as a line.
        if analysis["monthly_totals"] is not None:
            months = analysis["monthly_totals"]
            fig, ax = plt.subplots(figsize=(8, 4))
            fig.patch.set_facecolor("#f6f4ee"); ax.set_facecolor("#f6f4ee")
            ax.plot(months["month"], months["sales"], marker="o", color="#0d5c46", linewidth=2.5, markerfacecolor="#b8862b")
            ax.fill_between(months["month"], months["sales"], alpha=0.12, color="#0d5c46")
            ax.set_title("Monthly sales")
            ax.set_ylabel("Sales (₹)")
            plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
            ws.add_image(XLImage(_png(fig)), f"A{row}")
            row += 19
            ws[f"A{row}"] = analysis["captions"]["monthly"]
            row += 2
        # Sales by city, as bars.
        cities = analysis["city_totals"]
        fig, ax = plt.subplots(figsize=(8, 4))
        fig.patch.set_facecolor("#f6f4ee"); ax.set_facecolor("#f6f4ee")
        ax.bar(cities["city"], cities["sales"], color=["#0d5c46", "#2e8564", "#7fb298", "#b8862b"][:len(cities)])
        ax.set_title("Sales by city")
        ax.set_ylabel("Sales (₹)")
        ws.add_image(XLImage(_png(fig)), f"A{row}")
        row += 19
        ws[f"A{row}"] = analysis["captions"]["by_city"]
        row += 2
        # Top 10 products, as bars.
        top = analysis["product_totals"].sort_values(
            "sales", ascending=False).head(10)
        fig, ax = plt.subplots(figsize=(8, 4))
        fig.patch.set_facecolor("#f6f4ee"); ax.set_facecolor("#f6f4ee")
        ax.barh(top["product"][::-1], top["sales"][::-1], color="#0d5c46")
        ax.set_title("Top 10 products by sales")
        ax.set_xlabel("Sales (₹)")
        ws.add_image(XLImage(_png(fig)), f"A{row}")
        row += 19
        ws[f"A{row}"] = analysis["captions"]["top_products"]
        return row

    # The Forecast sheet: next month's prediction + range + how wrong the
    # forecast was last time. Forecast numbers are model outputs, so they
    # are plain values, not formulas — the holdout score next to them is
    # what makes them honest.
    def _sheet_forecast(self, wb, forecast=None, top_products=None):
        from ml.forecast import HONESTY_LINE
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
        ws = wb.create_sheet("Forecast")
        ws["A1"] = "Forecast — Agle mahine ka andaza (a guess, not a guarantee)"
        ws["A1"].font = Font(bold=True, size=14)
        if forecast is None or forecast.get("status") != "ok":
            ws["A3"] = "Forecast not run yet."
            if forecast is not None:
                ws["A4"] = forecast.get("reason", "")
            ws["A6"] = HONESTY_LINE
            ws.column_dimensions["A"].width = 60
            return ws
        # Headline: next month, best guess, and the likely range.
        ws["A3"] = f"Next month ({forecast['month_label']}) — best guess"
        ws["B3"] = round(forecast["monthly_total"])
        ws["B3"].number_format = "#,##0"
        ws["A4"] = "Likely range — low"
        ws["B4"] = round(forecast["monthly_low"])
        ws["B4"].number_format = "#,##0"
        ws["A5"] = "Likely range — high"
        ws["B5"] = round(forecast["monthly_high"])
        ws["B5"].number_format = "#,##0"
        # How accurate the forecast has been: holdout score, next to the guess.
        ws["A7"] = "Method used"
        ws["B7"] = str(forecast["method"])
        ws["A8"] = "Baseline (seasonal-naive) MAPE on holdout"
        if forecast.get("baseline_mape") is not None:
            ws["B8"] = f"{forecast['baseline_mape']:.1f}%"
        ws["A9"] = "Model MAPE on holdout"
        ws["B9"] = (f"{forecast['mape']:.1f}%" if forecast.get("mape")
                    is not None else "")
        ws["A10"] = "Model MAE on holdout (₹ per day)"
        if forecast.get("mae") is not None:
            ws["B10"] = round(forecast["mae"])
            ws["B10"].number_format = "#,##0"
        ws["A11"] = "Holdout"
        ws["B11"] = (f"last {forecast['holdout_days']} days "
                      f"({forecast['holdout_from']} to {forecast['holdout_to']})")
        row = 13
        # All methods on the same holdout, so the winner is easy to check.
        if forecast.get("all_scores"):
            ws[f"A{row}"] = "All methods on the same holdout (MAPE):"
            ws[f"A{row}"].font = Font(bold=True, size=12, color="0D5C46")
            row += 1
            for method, score in forecast["all_scores"].items():
                mark = " (winner)" if method == forecast["method"] else ""
                ws[f"A{row}"] = f"{method}{mark}"
                ws[f"B{row}"] = f"{score['mape']:.1f}%"
                row += 1
            row += 1
        for note in forecast.get("notes", []):
            ws[f"A{row}"] = note
            row += 1
        ws[f"A{row}"] = HONESTY_LINE
        row += 2
        # Product forecasts: how much to order next month, in units.
        if top_products:
            ws[f"A{row}"] = "Top products — how much to order next month (units)"
            ws[f"A{row}"].font = Font(bold=True, size=12, color="0D5C46")
            row += 1
            headers = ["Product", "City", "Order (units)", "Range low",
                       "Range high", "Holdout MAPE", "Note"]
            for i, head in enumerate(headers, start=1):
                cell = ws.cell(row=row, column=i, value=head)
                cell.font = Font(bold=True)
            row += 1
            for item in top_products:
                ws.cell(row=row, column=1, value=str(item.get("product", "")))
                ws.cell(row=row, column=2, value=str(item.get("city", "")))
                if item.get("status") == "ok":
                    ws.cell(row=row, column=3, value=item["order_qty"])
                    ws.cell(row=row, column=4, value=item["order_low"])
                    ws.cell(row=row, column=5, value=item["order_high"])
                    ws.cell(row=row, column=6,
                           value=(f"{item['mape']:.0f}%"
                                  if item.get("mape") is not None else ""))
                else:
                    ws.cell(row=row, column=7,
                           value="not enough data for this product")
                row += 1
        ws.column_dimensions["A"].width = 42
        ws.column_dimensions["B"].width = 18
        for col in range(3, 8):
            ws.column_dimensions[get_column_letter(col)].width = 16
        return ws

    # The Audit Log sheet: every cleaning decision, one row each.
    def _sheet_audit_log(self, wb, clean_result):
        from openpyxl.utils import get_column_letter
        ws = wb.create_sheet("Audit Log")
        from utils.audit import COLUMNS
        ws.append(COLUMNS)
        for entry in clean_result["audit"]:
            ws.append([entry.get(col, "") for col in COLUMNS])
        ws.auto_filter.ref = ws.dimensions
        ws.freeze_panes = "A2"
        for col in range(1, ws.max_column + 1):
            ws.column_dimensions[get_column_letter(col)].width = 18
        return ws

    # Build the workbook. Returns the Excel file as bytes.
    def build_workbook(self, clean_result, analysis, check_report=None,
                       forecast=None, top_products=None):
        from openpyxl import Workbook
        clean = clean_result["cleaned"]
        wb = Workbook()
        wb.remove(wb.active)  # start with no sheets, add our own four
        cols = self._sheet_clean_data(wb, clean)
        ws, next_row = self._sheet_dashboard(wb, clean, analysis,
                                             check_report, cols)
        self._add_charts(ws, next_row, analysis)
        self._sheet_audit_log(wb, clean_result)
        self._sheet_forecast(wb, forecast, top_products)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.getvalue()

    # Run the whole Reporter: workbook + both summaries.
    def report(self, clean_result, analysis, check_report=None,
               forecast=None, top_products=None, pairs=None):
        summary = self.build_summary(clean_result, analysis, check_report,
                                     pairs)
        from agents.html_report import build_html_report
        html_report = build_html_report(analysis, check_report, forecast,
                                        pairs)
        workbook = self.build_workbook(clean_result, analysis, check_report,
                                       forecast, top_products)
        return {"summary_hindi": summary["hindi"],
                "summary_english": summary["english"],
                "used_llm": summary["used_llm"],
                "llm_notes": summary["llm_notes"],
                "workbook_bytes": workbook,
                "html_report": html_report}


# Run the reporter on a file from the command line.
if __name__ == "__main__":
    import sys
    from agents.analyst import HisaabAgent
    from agents.checker import SawaalAgent
    from agents.cleaner import SafaiAgent
    from utils.file_reader import read_file

    path = sys.argv[1]
    use_llm = "--no-llm" not in sys.argv
    data = read_file(path)
    clean_result = SafaiAgent().clean(data["main"])
    stock = None
    for name, sheet in data["sheets"].items():
        if "stock" in name.lower():
            stock = sheet
    analysis = HisaabAgent().analyse(clean_result["cleaned"], stock)
    check = SawaalAgent().verify(analysis, clean_result, path)
    # The ML step: forecast + product forecasts, for the Forecast sheet.
    from ml.basket import basket_analysis
    from ml.forecast import forecast_sales, forecast_top_products
    forecast = forecast_sales(clean_result["cleaned"])
    top_products = forecast_top_products(clean_result["cleaned"], analysis)
    pairs = basket_analysis(clean_result["cleaned"])
    result = BataoAgent(use_llm=use_llm).report(clean_result, analysis, check,
                                                forecast, top_products, pairs)
    with open("report.xlsx", "wb") as f:
        f.write(result["workbook_bytes"])
    with open("summary_hindi.txt", "w", encoding="utf-8") as f:
        f.write(result["summary_hindi"])
    with open("summary_english.txt", "w", encoding="utf-8") as f:
        f.write(result["summary_english"])
    print("Wrote: report.xlsx, summary_hindi.txt, summary_english.txt")
    print(f"LLM used: {result['used_llm']}")
    for note in result["llm_notes"]:
        print(f"LLM note: {note}")
    print("\n--- Hindi summary ---\n" + result["summary_hindi"])
    print("\n--- English summary ---\n" + result["summary_english"])
