# Anomaly detection: find days when sales were strange — and check WHY
# before shouting. An anomaly is a number, a cause, and an action.
import os
import sys

# Let this file run on its own: python ml/anomaly.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from agents.analyst import _clean_stock, inr
from utils.festivals import festival_name

# Flag a day only if BOTH hold: |z| over 2.5, AND the rupee impact is big.
Z_LIMIT = 2.5
# Impact is big if it is over Rs 5,000, or over 20% of what was expected.
BIG_RUPEES = 5000
BIG_SHARE = 0.2
# A product that stops selling: flag it if it has been quiet for this long.
# At least 5 days, or twice its usual gap between selling days.
MIN_ZERO_DAYS = 5
# Isolation Forest is a second opinion only, and only with 90+ days of data.
MIN_DAYS_ISOLATION_FOREST = 90


def _weekday_stats(series):
    # For each day, the mean and std of the same weekday, without that day.
    # Zero days count: a product that sells once a week has mostly zero
    # days, so a zero day is normal and must not look like a drop. Leave
    # one-out: a day must not set its own expected value. If one weekday
    # has too few days to judge (under 5), fall back to all days of that
    # series — a rough average is better than no expected value at all,
    # and the flag still needs a big rupee impact on top of the z-score.
    out = {}
    days = pd.DataFrame({"value": series.values}, index=series.index)
    days["dow"] = days.index.day_of_week
    pooled = (float(days["value"].mean()),
              float(days["value"].std())) if len(days) >= 5 else (None, None)
    for day, row in days.iterrows():
        same = days[(days["dow"] == row["dow"]) & (days.index != day)]["value"]
        if len(same) >= 5:
            out[day] = (float(same.mean()), float(same.std()))
        else:
            out[day] = pooled
    return out


def _flagged(series, product_level=False):
    # Z-score flags for one daily series. Returns a list of dicts.
    # Both rules must hold: |z| > 2.5 AND a big rupee impact.
    # Whole shop: impact over Rs 5,000, or over 20% of the expected day.
    # One product: only the Rs 5,000 rule. A Rs 475 soap day is a real
    # spike for that soap, but it is still small money — a small wiggle
    # is never flagged, however big it looks in percent.
    stats = _weekday_stats(series)
    found = []
    for day, value in series.items():
        expected, std = stats[day]
        if expected is None or std is None or std <= 0:
            continue
        z = (value - expected) / std
        impact = abs(value - expected)
        big = impact > BIG_RUPEES
        if not product_level:
            big = big or impact > BIG_SHARE * expected
        if abs(z) > Z_LIMIT and big:
            found.append({"date": day, "actual": float(value),
                          "expected": expected, "z": float(z),
                          "impact": impact})
    return found


def _daily_series(clean, product=None, city=None):
    # One daily series: total sales, or one product in one city.
    part = clean[clean["date"].notna()].copy()
    if product is not None:
        part = part[part["product"] == product]
    if city is not None:
        part = part[part["city"] == city]
    if len(part) == 0:
        return None
    part["day"] = pd.to_datetime(part["date"]).dt.date
    daily = part.groupby("day")["amount"].sum().sort_index()
    full = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    series = daily.reindex([d.date() for d in full], fill_value=0.0)
    series.index = pd.to_datetime(series.index)
    return series


def _rows_that_day(clean, day, product=None, city=None):
    # How many bill rows were there on this day? Fewer rows than usual
    # means the file may be missing data — a gap looks like a sales drop.
    part = clean[clean["date"].notna()].copy()
    part["day"] = pd.to_datetime(part["date"]).dt.date
    if product is not None:
        part = part[part["product"] == product]
    if city is not None:
        part = part[part["city"] == city]
    per_day = part.groupby("day").size()
    if len(per_day) == 0:
        return 0, 0
    typical = float(per_day.median())
    return int(per_day.get(day.date(), 0)), typical


def _biggest_bill(clean, day, product=None, city=None):
    # The biggest single bill on this day, and the day's total.
    part = clean[clean["date"].notna()].copy()
    part["day"] = pd.to_datetime(part["date"]).dt.date
    part = part[part["day"] == day.date()]
    if product is not None:
        part = part[part["product"] == product]
    if city is not None:
        part = part[part["city"] == city]
    if len(part) == 0:
        return 0.0, 0.0
    total = float(part["amount"].sum())
    biggest = float(part.groupby("bill_no")["amount"].sum().max())
    return biggest, total


def _cause(clean, stock, level, product, city, day, actual, expected,
           median_bill=0.0):
    # Why did this happen? Check in this order: stock-out, festival,
    # one big bill, missing data. If nothing fits, say so plainly.
    # Never give a false confident explanation.
    is_drop = actual < expected
    if is_drop:
        # 1. Stock-out? The product's stock is 0 on the Stock sheet.
        if stock is not None and product and city:
            row = stock[(stock["product"] == product)
                        & (stock["city"] == city)]
            if len(row) and float(row.iloc[0]["stock_qty"]) == 0:
                return (f"{product} in {city} is out of stock (stock is 0) — "
                        "sales stopped because there is nothing to sell",
                        "Order stock")
        # 2. Missing data? Far fewer rows than usual that day.
        rows, typical = _rows_that_day(clean, day, product, city)
        if typical > 0 and rows < 0.5 * typical:
            return (f"Only {rows} rows that day, usually about {typical:.0f} — "
                    "the file may be missing data, it is not a sales drop",
                    "Watch")
        return ("Sales dropped, no clear reason found — watch it", "Watch")
    # A spike, not a drop.
    # 1. Festival? A festival week explains a jump.
    name = festival_name(day)
    if name:
        return (f"{name} festival week — the jump is normal, not a problem",
                "Ignore — festival")
    # 2. One big bill? One bill that is most of the day AND far bigger than
    # a normal bill. A normal big bill (Atta for Rs 1,800) is not a bulk bill.
    biggest, total = _biggest_bill(clean, day, product, city)
    if (total > 0 and biggest > 0.5 * total
            and biggest > 5 * median_bill):
        return (f"One big bill of {inr(biggest)} — not a trend, "
                "do not forecast from it", "Ignore — one big bill")
    return ("Sales jumped, no clear reason found — watch it", "Watch")


def _zero_runs(clean, stock):
    # A product that usually sells, but has not sold for many days in a row.
    # A zero-run at the end of the data is a stock-out until proved otherwise.
    out = []
    dated = clean[clean["date"].notna()].copy()
    if len(dated) == 0:
        return out
    dated["day"] = pd.to_datetime(dated["date"]).dt.date
    # The main block of days, not the raw first/last date: a lone misread
    # date far from the rest would stretch the span and hide the stock-out.
    days = sorted(dated["day"].unique())
    blocks, start = [], 0
    for i in range(1, len(days) + 1):
        if i == len(days) or (days[i] - days[i - 1]).days > 30:
            blocks.append(days[start:i])
            start = i
    block = max(blocks, key=len)
    last_day, first_day = block[-1], block[0]
    span = (last_day - first_day).days + 1
    for (product, city), part in dated.groupby(["product", "city"]):
        part = part.copy()
        part["day"] = pd.to_datetime(part["date"]).dt.date
        selling_days = part["day"].nunique()
        # Rare products go quiet all the time. Only watch regular sellers.
        if selling_days < 10:
            continue
        last_sale = max(part["day"])
        quiet = (last_day - last_sale).days
        # Usual gap between selling days, from this product's own history.
        usual_gap = span / selling_days
        limit = max(MIN_ZERO_DAYS, 2 * usual_gap)
        if quiet < limit:
            continue
        # Why is it quiet? The Stock sheet knows.
        cause, action = (f"has not sold for {quiet} days (usually sells "
                         f"every {usual_gap:.0f} days), no clear reason — "
                         "watch it", "Watch")
        if stock is not None:
            row = stock[(stock["product"] == product)
                        & (stock["city"] == city)]
            if len(row) and float(row.iloc[0]["stock_qty"]) == 0:
                cause = (f"Stock finished — has not sold for {quiet} days "
                         "and the stock is 0, so sales stopped because "
                         "there is nothing to sell")
                action = "Order stock"
        out.append({"level": "product", "product": product, "city": city,
                    "date": pd.Timestamp(last_day), "actual": 0.0,
                    "expected": None, "z": None, "impact": None,
                    "cause": cause, "action": action,
                    "source": "zero-run",
                    "detail": f"no sale for {quiet} days, usually sells every "
                              f"{usual_gap:.0f} days"})
    return out


def _isolation_forest_flags(clean):
    # Second opinion only. Catches weird combinations (normal total, but one
    # product at 90% — a data-entry error, not a real day). Never the main alarm.
    dated = clean[clean["date"].notna()].copy()
    if len(dated) == 0:
        return []
    dated["day"] = pd.to_datetime(dated["date"]).dt.date
    per_day = dated.groupby("day").agg(
        total=("amount", "sum"), bills=("bill_no", "nunique"),
        quantity=("quantity", "sum")).reset_index()
    top = dated.groupby(["day", "product"])["amount"].sum().reset_index()
    top = top.sort_values("amount", ascending=False).drop_duplicates("day")
    per_day = per_day.merge(top[["day", "amount"]].rename(
        columns={"amount": "top_amount"}), on="day", how="left")
    per_day["top_share"] = per_day["top_amount"] / per_day["total"]
    # Only days with enough history count: 90 days or more.
    if len(per_day) < MIN_DAYS_ISOLATION_FOREST:
        return []
    from sklearn.ensemble import IsolationForest

    features = per_day[["total", "bills", "quantity", "top_share"]].fillna(0)
    model = IsolationForest(contamination=0.03, random_state=42)
    model.fit(features)
    per_day["flag"] = model.predict(features) == -1
    return [pd.Timestamp(d) for d in per_day[per_day["flag"]]["day"]]


def detect_anomalies(clean, stock=None):
    # Find strange days, then check WHY before alerting. Every anomaly is
    # a number, a probable cause, and an action. Never just a number.
    clean_stock = _clean_stock(stock) if stock is not None else None
    # The median bill, for the "one big bill" check. A bulk bill must be
    # far bigger than a normal bill, not just the biggest bill of a quiet day.
    if "bill_no" in clean.columns and len(clean):
        median_bill = float(clean.groupby("bill_no")["amount"].sum().median())
    else:
        median_bill = 0.0
    found = []
    # 1. Total daily sales, whole shop.
    total = _daily_series(clean)
    if total is not None:
        for flag in _flagged(total):
            cause, action = _cause(clean, clean_stock, "day", None, None,
                                   flag["date"], flag["actual"],
                                   flag["expected"], median_bill)
            found.append({"level": "day", "product": None, "city": None,
                          "date": flag["date"], "actual": flag["actual"],
                          "expected": flag["expected"], "z": flag["z"],
                          "impact": flag["impact"], "cause": cause,
                          "action": action, "source": "z-score",
                          "detail": f"total sales {inr(flag['actual'])} vs "
                                    f"expected {inr(flag['expected'])}"})
    # 2. Each product in each city. A problem in one shop is not a problem
    # in the whole business, and the owner needs to know which one.
    for (product, city), part in clean.groupby(["product", "city"]):
        series = _daily_series(clean, product, city)
        if series is None or len(series) < 30:
            continue
        for flag in _flagged(series, product_level=True):
            cause, action = _cause(clean, clean_stock, "product", product,
                                   city, flag["date"], flag["actual"],
                                   flag["expected"], median_bill)
            found.append({"level": "product", "product": product,
                          "city": city, "date": flag["date"],
                          "actual": flag["actual"],
                          "expected": flag["expected"], "z": flag["z"],
                          "impact": flag["impact"], "cause": cause,
                          "action": action, "source": "z-score",
                          "detail": f"{product} in {city}: "
                                    f"{inr(flag['actual'])} vs expected "
                                    f"{inr(flag['expected'])}"})
    # 3. Products that have gone quiet at the end of the data.
    found.extend(_zero_runs(clean, clean_stock))
    # 4. Isolation Forest, second opinion. Only days the z-score missed.
    seen = {(f["level"], f["product"], f["city"], f["date"]) for f in found}
    for day in _isolation_forest_flags(clean):
        if ("day", None, None, day) in seen:
            continue
        total_day = total[total.index == day]
        actual = float(total_day.iloc[0]) if len(total_day) else 0.0
        cause, action = _cause(clean, clean_stock, "day", None, None, day,
                               actual, actual, median_bill)
        found.append({"level": "day", "product": None, "city": None,
                      "date": day, "actual": actual, "expected": None,
                      "z": None, "impact": None, "cause": cause,
                      "action": action, "source": "isolation-forest",
                      "detail": "unusual combination of sales, bills and "
                                "quantities that day"})
    # Newest first, so the owner sees the latest problem at the top.
    found.sort(key=lambda f: f["date"], reverse=True)
    return found


# Run the anomaly check on a file from the command line.
if __name__ == "__main__":
    import sys
    from agents.cleaner import SafaiAgent
    from utils.file_reader import read_file

    path = sys.argv[1]
    data = read_file(path)
    clean = SafaiAgent().clean(data["main"])["cleaned"]
    stock = None
    for name, sheet in data["sheets"].items():
        if "stock" in name.lower():
            stock = sheet
    found = detect_anomalies(clean, stock)
    print(f"{len(found)} anomalies found.")
    for item in found:
        what = (f"{item['product']} ({item['city']})" if item["product"]
                else "whole shop")
        print(f"{item['date'].date()} — {what}: {item['cause']} "
              f"[{item['action']}] ({item['source']})")
