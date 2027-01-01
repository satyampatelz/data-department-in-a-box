# Hisaab Agent: counts the cleaned data and finds what to do next.
import math
import os
import sys

# Let this file run on its own: python agents/analyst.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import plotly.express as px
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from agents.cleaner import _display_name, _normalise_product
from utils.parse_numbers import clean_number

# Stock aane me kitne din lagte hain. Default 3 days, shown in the output.
LEAD_TIME_DAYS = 3
# Order kitne din ka stock ek baar me: 30 days.
ORDER_DAYS = 30


def inr(value):
    # Format a number like Indian rupees: 251824 -> ₹2,51,824.
    # Missing or invalid money is shown as missing, never as zero.
    if value is None or isinstance(value, bool):
        return "₹—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "₹—"
    if not math.isfinite(number):
        return "₹—"
    value = int(round(number))
    text = str(abs(value))
    if len(text) <= 3:
        out = text
    else:
        out = text[-3:]
        rest = text[:-3]
        while rest:
            out = rest[-2:] + "," + out
            rest = rest[:-2]
    if value < 0:
        out = "-" + out
    return "₹" + out


def _clean_stock(stock):
    # The Stock sheet is raw text. Clean it the same way the Safai Agent does.
    work = stock.copy()
    # Find the columns by role: product, city, stock qty.
    cols = {c.lower().strip(): c for c in work.columns}
    product_col = cols.get("product")
    city_col = cols.get("city")
    stock_col = None
    for key in cols:
        if "stock" in key:
            stock_col = cols[key]
    if product_col is None or city_col is None or stock_col is None:
        return None
    out = pd.DataFrame()
    out["product"] = [_display_name(_normalise_product(p))
                      for p in work[product_col]]
    out["city"] = [str(c).strip() for c in work[city_col]]
    # Missing stock stays missing. It is not the same as zero stock.
    out["stock_qty"] = [clean_number(v)[0] for v in work[stock_col]]
    # The same product and city may be split over two stock rows.
    return out.groupby(["product", "city"], as_index=False)["stock_qty"].sum(
        min_count=1)


def _bill_count(frame):
    # Bills are only countable when the file has bill numbers. Without
    # them, rows are rows — never pretend each row is a bill.
    if "bill_no" in frame.columns:
        vals = frame["bill_no"].astype(str).str.strip()
        return int(vals[vals != ""].nunique())
    return 0


class HisaabAgent:
    # The analyst. It only reads the CLEANED data from Safai, never the raw file.
    def __init__(self, lead_time_days=LEAD_TIME_DAYS):
        self.lead_time_days = lead_time_days

    # Totals: grand, city, product, monthly. Exact arithmetic, never approximate.
    def _totals(self, clean):
        grand = float(clean["amount"].sum())
        by_city = clean.groupby("city")["amount"].sum().reset_index()
        by_city.columns = ["city", "sales"]
        by_product = clean.groupby("product")["amount"].sum().reset_index()
        by_product.columns = ["product", "sales"]
        # Rows with no date stay in the grand total, but not in monthly totals.
        dated = clean[clean["date"].notna()].copy()
        no_date_amount = float(clean[clean["date"].isna()]["amount"].sum())
        by_month = None
        if len(dated):
            dated["month"] = dated["date"].apply(lambda d: f"{d.year}-{d.month:02d}")
            by_month = dated.groupby("month")["amount"].sum().reset_index()
            by_month.columns = ["month", "sales"]
        # Cross-checks: the parts must add up to the whole.
        checks = {
            "city_sum_ok": abs(float(by_city["sales"].sum()) - grand) <= 1,
            "product_sum_ok": abs(float(by_product["sales"].sum()) - grand) <= 1,
            "monthly_sum_ok": (by_month is None or
                               abs(float(by_month["sales"].sum())
                                   + no_date_amount - grand) <= 1),
            "no_date_amount": no_date_amount,
        }
        return grand, by_city, by_product, by_month, checks

    # ABC: rank products by PROFIT, not sales. A = top 80% of profit.
    def _abc(self, clean):
        work = clean.copy()
        work["profit_row"] = work["amount"] - work["quantity"] * work["cost_price"]
        table = work.groupby("product").agg(
            sales=("amount", "sum"), profit=("profit_row", "sum"),
            units=("quantity", "sum"), bills=("bill_no", "nunique")).reset_index()
        table = table.sort_values("profit", ascending=False).reset_index(drop=True)
        total_profit = float(table["profit"].sum())
        if total_profit > 0:
            table["profit_share"] = 100 * table["profit"] / total_profit
        else:
            # No positive profit means no honest profit share to show.
            table["profit_share"] = 0.0
        table["cumulative_share"] = table["profit_share"].cumsum()
        # A: products that together reach 80% of profit — the product that
        # crosses 80% is still A (it is part of reaching 80%). Same for B/95%.
        # Loss-making products are always C, never A or B.
        groups = []
        previous_share = 0.0
        for _, row in table.iterrows():
            if total_profit <= 0 or row["profit"] <= 0:
                groups.append("C")
            elif previous_share < 80:
                groups.append("A")
            elif previous_share < 95:
                groups.append("B")
            else:
                groups.append("C")
            previous_share = row["cumulative_share"]
        table["group"] = groups
        summary = []
        for name in ["A", "B", "C"]:
            part = table[table["group"] == name]
            summary.append({
                "group": name, "products": int(len(part)),
                "profit": float(part["profit"].sum()),
                "profit_share": float(part["profit"].sum() / total_profit * 100)
                if total_profit > 0 else 0.0,
                "sales": float(part["sales"].sum()),
            })
        return table, summary, total_profit

    # Dead stock + sell-through. Stock is per city, so dead stock is per city too.
    def _dead_stock(self, clean, stock):
        if stock is None:
            return None, None, 0.0
        sold = clean.groupby(["product", "city"]).agg(
            units=("quantity", "sum")).reset_index()
        merged = stock.merge(sold, on=["product", "city"], how="left")
        merged["units"] = merged["units"].fillna(0)
        # Cost price of each product, for the rupees stuck. Weighted by
        # units sold, so one odd row cannot set the whole product's cost.
        known = clean[clean["quantity"].notna() & clean["cost_price"].notna()]
        cost = {}
        for product, part in known.groupby("product"):
            units = float(part["quantity"].sum())
            if units:
                cost[product] = float(
                    (part["quantity"] * part["cost_price"]).sum() / units)
        merged["cost_price"] = merged["product"].map(cost)
        # Dead: stock is there, but nothing sold in the whole period.
        dead = merged[(merged["stock_qty"] > 0) & (merged["units"] == 0)].copy()
        dead["rupees_stuck"] = dead["stock_qty"] * dead["cost_price"]
        dead_rupees = float(dead["rupees_stuck"].sum())
        # Sell-through per product: sold / (sold + stock).
        total_stock = stock.groupby("product")["stock_qty"].sum(min_count=1)
        total_sold = clean.groupby("product")["quantity"].sum()
        rows = []
        for product in total_stock.index:
            sold_units = float(total_sold.get(product, 0))
            stock_units = total_stock[product]
            rows.append({
                "product": product, "units_sold": sold_units,
                "stock": stock_units,
                "sell_through": (sold_units / (sold_units + stock_units)
                                 if pd.notna(stock_units)
                                 and sold_units + stock_units else None),
            })
        sell_through = pd.DataFrame(rows).sort_values("sell_through")
        return dead, sell_through, dead_rupees

    # Segmentation: fast / slow / dead by simple rules. K-Means is only a label.
    def _segmentation(self, clean):
        work = clean.copy()
        work["profit_row"] = work["amount"] - work["quantity"] * work["cost_price"]
        # How many weeks did the shop sell, and in how many weeks did each product sell?
        work["week"] = work["date"].apply(
            lambda d: d.isocalendar()[:2] if d is not None and not pd.isna(d) else None)
        total_weeks = work["week"].nunique()
        table = work.groupby("product").agg(
            sales=("amount", "sum"), profit=("profit_row", "sum"),
            units=("quantity", "sum"), bills=("bill_no", "nunique"),
            weeks_sold=("week", "nunique")).reset_index()
        table["total_weeks"] = total_weeks
        # Rule: fast = sold in 75% of weeks or more. Slow = sold, but rarely.
        # Dead = no sale in the whole period.
        def rule(row):
            if row["units"] == 0:
                return "dead"
            if total_weeks and row["weeks_sold"] >= 0.75 * total_weeks:
                return "fast"
            return "slow"
        table["rule"] = table.apply(rule, axis=1)
        # K-Means on sales, profit, bills. Scaled first, so sales does not win by size.
        # A tiny shop may have only one or two products, so use fewer clusters.
        features = table[["sales", "profit", "bills"]].fillna(0).values
        cluster_count = min(3, len(table))
        if cluster_count <= 1 or float(features.std()) == 0:
            table["cluster"] = 0
        else:
            scaled = StandardScaler().fit_transform(features)
            model = KMeans(n_clusters=cluster_count, random_state=42, n_init=10)
            table["cluster"] = model.fit_predict(scaled)
        # Name each cluster by its average units per week: most = fast.
        # The lowest cluster is "dead" only if it truly sold nothing.
        table["units_per_week"] = (table["units"] / total_weeks
                                   if total_weeks else 0)
        order = (table.groupby("cluster")["units_per_week"].mean()
                 .sort_values(ascending=False).index.tolist())
        names = {}
        for position, cluster in enumerate(order):
            if position == 0:
                names[cluster] = "fast"
            elif position == len(order) - 1 and len(order) > 1:
                lowest_mean = table[table["cluster"] == cluster]["units"].mean()
                names[cluster] = "dead" if lowest_mean == 0 else "slow"
            else:
                names[cluster] = "slow"
        table["kmeans_label"] = table["cluster"].map(names)
        # The rules are the truth. K-Means only agrees or disagrees.
        table["kmeans_agrees"] = table["rule"] == table["kmeans_label"]
        agreement = float(table["kmeans_agrees"].mean())
        return table, agreement

    # Reorder list, per product and city. Order now if stock runs out in 3 days.
    def _reorder(self, clean, stock):
        if stock is None:
            return None
        # Selling days = days the shop actually sold something.
        selling_days = int(clean["date"].nunique())
        sold = clean.groupby(["product", "city"]).agg(
            units=("quantity", "sum"), sales=("amount", "sum")).reset_index()
        # Weighted price (sales / units), not a plain mean of row prices:
        # a 1-unit row must not count as much as a 100-unit row.
        sold["avg_price"] = sold.apply(
            lambda r: r["sales"] / r["units"] if r["units"] else None, axis=1)
        merged = stock.merge(sold, on=["product", "city"], how="left")
        merged["units"] = merged["units"].fillna(0)
        merged["daily_rate"] = (merged["units"].clip(lower=0)
                                / selling_days if selling_days else 0)
        merged["days_left"] = merged.apply(
            lambda r: (r["stock_qty"] / r["daily_rate"]
                       if r["daily_rate"] > 0 else float("inf")), axis=1)
        merged["reorder_point"] = merged["daily_rate"] * self.lead_time_days
        # Order now if stock finishes within the lead time. Order 30 days of stock.
        merged["status"] = merged["days_left"].apply(
            lambda d: "order now" if d <= self.lead_time_days else "ok")
        merged["order_qty"] = merged.apply(
            lambda r: (math.ceil(r["daily_rate"] * ORDER_DAYS)
                       if r["status"] == "order now" else 0), axis=1)
        # Money lost per day if the shelf stays empty.
        merged["lost_per_day"] = merged.apply(
            lambda r: (r["daily_rate"] * r["avg_price"]
                       if r["status"] == "order now" and pd.notna(r["avg_price"])
                       else 0), axis=1)
        return merged.sort_values("days_left").reset_index(drop=True)

    # Charts for the app. Every chart gets one Hindi caption, from the data.
    def _charts(self, by_month, by_city, product_totals):
        charts, captions = {}, {}
        if by_month is not None:
            fig = px.line(by_month, x="month", y="sales", markers=True,
                          title="Monthly sales")
            fig.update_layout(xaxis_title="Month", yaxis_title="Sales (₹)")
            charts["monthly"] = fig
            best = by_month.loc[by_month["sales"].idxmax()]
            captions["monthly"] = (f"{best['month']} sabse bada mahina tha — "
                                   f"{inr(best['sales'])} ki sales.")
        top_city = by_city.loc[by_city["sales"].idxmax()]
        fig = px.bar(by_city, x="city", y="sales", title="Sales by city")
        fig.update_layout(xaxis_title="City", yaxis_title="Sales (₹)")
        charts["by_city"] = fig
        captions["by_city"] = (f"{top_city['city']} me sales sabse zyada hai — "
                               f"{inr(top_city['sales'])}.")
        top = product_totals.sort_values("sales", ascending=False).head(10)
        fig = px.bar(top, x="sales", y="product", orientation="h",
                     title="Top 10 products by sales")
        fig.update_layout(xaxis_title="Sales (₹)", yaxis_title="Product")
        charts["top_products"] = fig
        captions["top_products"] = (f"{top.iloc[0]['product']} sabse zyada bikta hai "
                                    f"— {inr(top.iloc[0]['sales'])} ki sales.")
        captions_en = {}
        if "monthly" in captions:
            best = by_month.loc[by_month["sales"].idxmax()]
            captions_en["monthly"] = (f"{best['month']} was the biggest "
                                      f"month — {inr(best['sales'])} in sales.")
        captions_en["by_city"] = (f"{top_city['city']} has the highest "
                                  f"sales — {inr(top_city['sales'])}.")
        captions_en["top_products"] = (f"{top.iloc[0]['product']} sells "
                                       f"the most — {inr(top.iloc[0]['sales'])}.")
        return charts, captions, captions_en

    # Three decision lines, each ending in a rupee value. Max 3.
    def _decision_lines(self, abc_summary, abc_table, dead, dead_rupees, reorder):
        lines = []
        # Line 1: ABC — the products that give most of the profit.
        a_part = abc_summary[0]
        a_names = abc_table[abc_table["group"] == "A"]["product"].tolist()
        shown = ", ".join(a_names[:3])
        if len(a_names) > 3:
            shown += f" aur {len(a_names) - 3} aur"
        if a_part["products"]:
            lines.append(f"{shown} — ye {a_part['products']} products tumhari "
                         f"{a_part['profit_share']:.0f}% kamai ({inr(a_part['profit'])}) "
                         f"dete hain. Inka stock kabhi khatam mat hone do.")
        # Line 2: dead stock — money stuck on the shelf.
        if dead is not None and len(dead):
            names = ", ".join(f"{r['product']} ({r['city']})"
                              for _, r in dead.iterrows())
            lines.append(f"{inr(dead_rupees)} ka stock pada hai jo bik nahi raha "
                         f"— {names}. 20% discount pe nikalo, paise wapas lao.")
        # Line 3: reorder — the first product that runs out.
        if reorder is not None:
            urgent = reorder[reorder["status"] == "order now"]
            if len(urgent):
                first = urgent.iloc[0]
                lines.append(f"{first['product']} {first['city']} me khatam hai — "
                             f"abhi {int(first['order_qty'])} order karo, nahi to "
                             f"har din {inr(first['lost_per_day'])} ki sales jayegi.")
        return lines[:3]

    # Extra honest insights: trend, average bill, city share, loss products.
    def _insights(self, work, grand, by_city, by_product, by_month,
                  abc_table):
        insights = {}
        bills = _bill_count(work)
        # Returns are negative rows. Net sales already include them;
        # show gross and returns separately so the owner sees both.
        neg = work[work["amount"] < 0]
        insights["returns_count"] = int(len(neg))
        insights["returns_rupees"] = float(-neg["amount"].sum()) if len(neg) else 0.0
        insights["gross_sales"] = float(work.loc[work["amount"] > 0, "amount"].sum())
        insights["return_rate_pct"] = (100 * insights["returns_rupees"]
                                       / insights["gross_sales"]
                                       if insights["gross_sales"] else 0.0)
        # City and product ranking with share, for the report tables.
        insights["city_ranking"] = [
            {"city": str(r["city"]), "sales": float(r["sales"]),
             "share_pct": 100 * float(r["sales"]) / grand if grand else 0.0}
            for _, r in by_city.sort_values("sales", ascending=False).iterrows()]
        insights["product_ranking"] = [
            {"product": str(r["product"]), "sales": float(r["sales"]),
             "share_pct": 100 * float(r["sales"]) / grand if grand else 0.0}
            for _, r in by_product.sort_values("sales", ascending=False).head(10).iterrows()]
        insights["price_changes"] = self._price_changes(work)
        insights["bills"] = bills
        insights["avg_bill"] = grand / bills if bills else None
        if len(by_city) and grand:
            top_city = by_city.loc[by_city["sales"].idxmax()]
            insights["top_city"] = str(top_city["city"])
            insights["top_city_share_pct"] = 100 * float(
                top_city["sales"]) / grand
        if len(by_product):
            bottom = by_product.loc[by_product["sales"].idxmin()]
            insights["bottom_product"] = str(bottom["product"])
            insights["bottom_product_sales"] = float(bottom["sales"])
        # Month-on-month trend from the last two months that have sales.
        insights["trend_pct"] = None
        if by_month is not None and len(by_month) >= 2:
            ordered = by_month.sort_values("month")
            prev, last = ordered.iloc[-2], ordered.iloc[-1]
            if float(prev["sales"]):
                insights["trend_pct"] = 100 * (
                    float(last["sales"]) - float(prev["sales"])
                ) / float(prev["sales"])
                insights["trend_from"] = str(prev["month"])
                insights["trend_to"] = str(last["month"])
        # Products sold at a loss — the owner must see these by name.
        insights["loss_products"] = []
        if abc_table is not None:
            losses = abc_table[abc_table["profit"] < 0].sort_values("profit")
            insights["loss_products"] = [
                {"product": str(r["product"]), "profit": float(r["profit"]),
                 "sales": float(r["sales"])}
                for _, r in losses.iterrows()]
            if len(abc_table):
                top = abc_table.iloc[0]
                insights["top_profit_product"] = str(top["product"])
                insights["top_profit"] = float(top["profit"])
        return insights

    # Price change per product: weighted price (sales/units) in the
    # first half of the period vs the second half. Only products with
    # enough rows on both sides; a hint with counts, never proof.
    def _price_changes(self, work):
        dated = work[work["date"].notna() & work["quantity"].notna()
                     & (work["quantity"] > 0) & (work["amount"] > 0)].copy()
        if len(dated) < 20:
            return []
        dated["d"] = pd.to_datetime(dated["date"])
        mid = dated["d"].median()
        out = []
        for product, part in dated.groupby("product"):
            first, second = part[part["d"] <= mid], part[part["d"] > mid]
            if len(first) < 8 or len(second) < 8:
                continue
            p1 = first["amount"].sum() / first["quantity"].sum()
            p2 = second["amount"].sum() / second["quantity"].sum()
            if not p1:
                continue
            change = 100 * (p2 - p1) / p1
            if abs(change) >= 5:
                out.append({"product": str(product),
                            "price_before": float(p1), "price_after": float(p2),
                            "change_pct": float(change),
                            "rows_before": int(len(first)),
                            "rows_after": int(len(second)),
                            "units_before": float(first["quantity"].sum()),
                            "units_after": float(second["quantity"].sum())})
        return sorted(out, key=lambda x: -abs(x["change_pct"]))[:5]

    # Run the whole analysis. clean = Safai's cleaned dataframe.
    # stock = the Stock sheet (raw, as read from the file) or None.
    def analyse(self, clean, stock=None):
        work = clean.copy()
        # Files without bill numbers must not crash ABC/segmentation.
        # A blank bill column keeps counts honest (0 known bills).
        if "bill_no" not in work.columns:
            work["bill_no"] = ""
        if "quantity" not in work.columns:
            work["quantity"] = float("nan")
        work["profit_row"] = (work["amount"]
                              - work["quantity"] * work["cost_price"]
                              if "cost_price" in work.columns else 0)
        grand, by_city, by_product, by_month, checks = self._totals(work)
        clean_stock = _clean_stock(stock) if stock is not None else None
        # Profit and margin. Without cost price there is no profit, no ABC.
        has_cost = "cost_price" in work.columns and work["cost_price"].notna().any()
        # Profit is only honest on rows where quantity AND cost are known.
        # Margin divides by those rows' sales only, and coverage says how
        # much of the sales the profit number actually covers.
        profit_coverage_pct = 0.0
        sales_with_cost = 0.0
        if has_cost:
            known = work[work["quantity"].notna()
                         & work["cost_price"].notna()].copy()
            sales_with_cost = float(known["amount"].sum())
            profit_coverage_pct = (100 * sales_with_cost / grand
                                   if grand else 0.0)
            abc_table, abc_summary, total_profit = self._abc(known)
            total_cost = float((known["quantity"]
                                * known["cost_price"]).sum())
            margin_pct = (100 * total_profit / sales_with_cost
                          if sales_with_cost > 0 else 0)
            margin_by_product = abc_table[["product", "sales", "profit", "units",
                                           "bills"]].copy()
            margin_by_product["margin_pct"] = (100 * margin_by_product["profit"]
                                               / margin_by_product["sales"])
            margin_by_city = known.groupby("city").agg(
                sales=("amount", "sum"), profit=("profit_row", "sum")).reset_index()
            margin_by_city["margin_pct"] = (100 * margin_by_city["profit"]
                                            / margin_by_city["sales"])
            segmentation, agreement = self._segmentation(work)
        else:
            abc_table, abc_summary = None, None
            total_profit, total_cost, margin_pct = 0.0, 0.0, 0.0
            margin_by_product, margin_by_city = None, None
            segmentation, agreement = None, None
        dead, sell_through, dead_rupees = self._dead_stock(work, clean_stock)
        reorder = self._reorder(work, clean_stock)
        charts, captions, captions_en = self._charts(by_month, by_city, by_product)
        decision_lines = []
        if has_cost:
            decision_lines = self._decision_lines(abc_summary, abc_table, dead,
                                                  dead_rupees, reorder)
        else:
            # Without cost there is no profit to rank. Say so, and still
            # give the one honest sales decision the data supports.
            top = by_product.sort_values("sales", ascending=False)
            if len(top) and grand:
                first = top.iloc[0]
                decision_lines = [
                    f"{first['product']} sabse zyada bikta hai "
                    f"({inr(first['sales'])}, kul sales ka "
                    f"{100 * float(first['sales']) / grand:.0f}%). "
                    "Profit ginne ke liye file me cost price wala column "
                    "jodo — bina cost ke profit ka andaza nahi lagaya."]
        return {
            "grand_total": grand,
            "city_totals": by_city,
            "product_totals": by_product,
            "monthly_totals": by_month,
            "checks": checks,
            "total_profit": total_profit,
            "total_cost": total_cost,
            "margin_pct": margin_pct,
            "margin_by_product": margin_by_product,
            "margin_by_city": margin_by_city,
            "abc_table": abc_table,
            "abc_groups": abc_summary,
            "dead_stock": dead,
            "sell_through": sell_through,
            "dead_stock_rupees": dead_rupees,
            "segmentation": segmentation,
            "kmeans_agreement": agreement,
            "reorder": reorder,
            "selling_days": int(work["date"].nunique()),
            "lead_time_days": self.lead_time_days,
            "decision_lines": decision_lines,
            "has_cost": bool(has_cost),
            "profit_coverage_pct": profit_coverage_pct,
            "sales_with_cost": sales_with_cost,
            "insights": self._insights(work, grand, by_city, by_product,
                                       by_month, abc_table),
            "charts": charts,
            "captions": captions,
            "captions_en": captions_en,
        }


# Run the analyst on a file from the command line.
if __name__ == "__main__":
    import sys
    from agents.cleaner import SafaiAgent
    from utils.file_reader import read_file

    path = sys.argv[1]
    data = read_file(path)
    agent = SafaiAgent()
    clean = agent.clean(data["main"])["cleaned"]
    # The Stock sheet, if the file has one.
    stock = None
    for name, sheet in data["sheets"].items():
        if "stock" in name.lower():
            stock = sheet
    result = HisaabAgent().analyse(clean, stock)
    print(f"Grand total: {inr(result['grand_total'])}")
    print(f"Total profit: {inr(result['total_profit'])} "
          f"(margin {result['margin_pct']:.1f}%)")
    print("Checks:", result["checks"])
    print("ABC groups:")
    for group in result["abc_groups"]:
        print(f"  {group['group']}: {group['products']} products, "
              f"{inr(group['profit'])} profit, {group['profit_share']:.1f}%")
    print(f"Dead stock: {inr(result['dead_stock_rupees'])}")
    print(f"K-Means agrees with the rules on "
          f"{result['kmeans_agreement'] * 100:.0f}% of products")
    print("Order now:")
    urgent = result["reorder"][result["reorder"]["status"] == "order now"]
    for _, row in urgent.iterrows():
        print(f"  {row['product']} ({row['city']}): stock {row['stock_qty']:.0f}, "
              f"{row['days_left']:.1f} days left, order {int(row['order_qty'])}")
    print("Decision lines:")
    for line in result["decision_lines"]:
        print(f"  - {line}")
