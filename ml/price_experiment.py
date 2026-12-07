# Price experiment #1: did the mustard-oil price rise change sales?
# The demo file has a planted price rise: Mustard Oil 1L costs 10% more
# (Rs 180 -> Rs 198) from 1 Oct 2026. This module measures what changed.
# Festival days are left out (Diwali week sells 3x, that is not price).
# A second oil with no price change is the control: if it moved the same
# way, the change is probably the season, not the price.
from datetime import date, timedelta
import os
import sys

# Let this file run on its own: python ml/price_experiment.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from utils.festivals import is_festival

# The planted change in the demo file. Real files pass their own dates.
CHANGE_DATE = date(2026, 10, 1)
PRODUCT = "Mustard Oil 1l"
CONTROL = "Cooking Oil 1l"
# Experiment #2 is a placebo: Sugar 1kg had NO price change (Rs 45 all
# four months), so the method must show a flat price. If its units still
# moved, that move is not a price effect — the method must say so.
PRODUCT2 = "Sugar 1kg"
CONTROL2 = "Rice 1kg"
# The demo file only covers Aug-Nov 2026. Older dates are misread dates.
START = date(2026, 8, 1)
END = date(2026, 11, 30)
# Fewer selling days than this, and the comparison is too thin to trust.
MIN_SELLING_DAYS = 7


def _calendar_days(start, end):
    # Every day in the range, except festival days. Sales are 0 on a day
    # with no rows, not missing — so the day stays in the average.
    days = []
    day = start
    while day <= end:
        if not is_festival(day):
            days.append(day)
        day += timedelta(days=1)
    return days


def _period_stats(part, days):
    # Daily units and revenue for one product, over the given calendar days.
    # Returns units/day, revenue/day, average price, and how many days the
    # product actually sold. Days with no sale count as 0 units.
    dated = part[part["date"].notna()].copy()
    if len(dated) == 0:
        return {"days": len(days), "selling_days": 0, "units_per_day": 0.0,
                "revenue_per_day": 0.0, "avg_price": None,
                "total_units": 0, "total_revenue": 0.0}
    dated["day"] = pd.to_datetime(dated["date"]).dt.date
    daily_qty = dated.groupby("day")["quantity"].sum()
    daily_amt = dated.groupby("day")["amount"].sum()
    qty = daily_qty.reindex(days, fill_value=0.0)
    amt = daily_amt.reindex(days, fill_value=0.0)
    total_units = float(qty.sum())
    total_revenue = float(amt.sum())
    selling = int((qty > 0).sum())
    price = (total_revenue / total_units) if total_units > 0 else None
    return {"days": len(days), "selling_days": selling,
            "units_per_day": total_units / len(days) if days else 0.0,
            "revenue_per_day": total_revenue / len(days) if days else 0.0,
            "avg_price": price, "total_units": total_units,
            "total_revenue": total_revenue}


def _pct_change(before, after):
    # Percent change from before to after. None if before is 0.
    if before == 0:
        return None
    return (after - before) / before * 100


def _match_product(clean, name):
    # Product names differ in case (1L vs 1l), so match ignoring case.
    return clean[clean["product"].astype(str).str.lower()
                 == name.lower()]


def price_change_effect(clean, product=PRODUCT, change_date=CHANGE_DATE,
                        control=CONTROL, start=START, end=END):
    # Compare one product before and after a price change date.
    # Returns a small table (before / after rows) plus one plain line.
    part = _match_product(clean, product)
    if len(part) == 0:
        return {"status": "no_data", "product": product,
                "reason": f"{product} never sold in this file."}
    days = _calendar_days(start, end)
    before_days = [d for d in days if d < change_date]
    after_days = [d for d in days if d >= change_date]
    before = _period_stats(part, before_days)
    after = _period_stats(part, after_days)
    if (before["selling_days"] < MIN_SELLING_DAYS
            or after["selling_days"] < MIN_SELLING_DAYS):
        return {"status": "not_enough_data", "product": product,
                "reason": (f"Only {before['selling_days']} selling days "
                           f"before and {after['selling_days']} after. "
                           "Too thin to compare.")}
    units_change = _pct_change(before["units_per_day"],
                               after["units_per_day"])
    revenue_change = _pct_change(before["revenue_per_day"],
                                 after["revenue_per_day"])
    price_before = before["avg_price"]
    price_after = after["avg_price"]
    table = [
        {"period": f"Before ({start:%d %b}–{change_date - timedelta(days=1):%d %b %Y})",
         "days": before["days"], "selling_days": before["selling_days"],
         "units_per_day": round(before["units_per_day"], 2),
         "revenue_per_day": round(before["revenue_per_day"], 2),
         "avg_price": round(price_before, 2) if price_before else None},
        {"period": f"After ({change_date:%d %b}–{end:%d %b %Y})",
         "days": after["days"], "selling_days": after["selling_days"],
         "units_per_day": round(after["units_per_day"], 2),
         "revenue_per_day": round(after["revenue_per_day"], 2),
         "avg_price": round(price_after, 2) if price_after else None},
    ]
    # The control: same weeks, a similar product with no price change.
    control_row = None
    if control:
        control_part = _match_product(clean, control)
        if len(control_part) > 0:
            c_before = _period_stats(control_part, before_days)
            c_after = _period_stats(control_part, after_days)
            control_row = {
                "product": control,
                "units_change_pct": _pct_change(c_before["units_per_day"],
                                                c_after["units_per_day"]),
                "revenue_change_pct": _pct_change(
                    c_before["revenue_per_day"], c_after["revenue_per_day"]),
            }
    # The plain line. The demo file is small and random, so this is a hint,
    # not proof — and the line says so when the control moved the same way.
    direction = "fell" if units_change < 0 else "rose"
    line = (f"{product}: price ₹{price_before:.0f} → ₹{price_after:.0f} "
            f"from {change_date:%d %b %Y}. Units/day {direction} "
            f"{abs(units_change):.0f}% "
            f"({before['units_per_day']:.2f} → {after['units_per_day']:.2f}), "
            f"revenue/day changed {revenue_change:+.0f}% "
            f"(₹{before['revenue_per_day']:.0f} → ₹{after['revenue_per_day']:.0f}).")
    if control_row and control_row["units_change_pct"] is not None:
        c_change = control_row["units_change_pct"]
        c_direction = "fell" if c_change < 0 else "rose"
        # Same direction as the product: probably the season, not the price.
        # Different direction: the season moved oils one way, but this
        # product did not follow — the price rise may have held it back.
        same_way = (units_change < 0) == (c_change < 0)
        if same_way:
            line += (f" {control} (no price change) units/day also "
                     f"{c_direction} {abs(c_change):.0f}% in the same weeks, "
                     f"so the change looks like the season, not the price.")
        else:
            # Control rose but this product did not follow. That only
            # points at the price if the price actually rose — Sugar's
            # price never changed, so its fall cannot be a price effect.
            if price_before and price_after and price_after > price_before:
                line += (f" {control} (no price change) units/day "
                         f"{c_direction} {abs(c_change):.0f}% in the same weeks, "
                         f"but {product} did not follow — the price rise may "
                         f"have held it back.")
            else:
                line += (f" {control} (no price change) units/day "
                         f"{c_direction} {abs(c_change):.0f}% in the same weeks, "
                         f"but {product} {direction} {abs(units_change):.0f}% "
                         f"anyway — its price did not change "
                         f"(₹{price_before:.0f} → ₹{price_after:.0f}), so the "
                         f"price did not cause this fall.")
    line += " Demo data is small, so this is a hint, not proof."
    return {"status": "ok", "product": product,
            "change_date": str(change_date),
            "price_before": price_before, "price_after": price_after,
            "units_change_pct": units_change,
            "revenue_change_pct": revenue_change,
            "table": table, "control": control_row, "line": line}


def price_change_effect_2(clean):
    # Experiment #2 (placebo): Sugar 1kg, same 1 Oct date, Rice 1kg as
    # the control. Sugar's price never changed, so a flat price is the
    # correct answer — any move in its units is not a price effect.
    return price_change_effect(clean, product=PRODUCT2,
                               control=CONTROL2)


# Run the experiment on a file from the command line.
if __name__ == "__main__":
    import sys

    from agents.cleaner import SafaiAgent
    from utils.file_reader import read_file

    path = sys.argv[1]
    data = read_file(path)
    clean = SafaiAgent().clean(data["main"])["cleaned"]
    result = price_change_effect(clean)
    if result["status"] != "ok":
        print(result["reason"])
        sys.exit(0)
    print(f"{'Period':<28}{'Days':>6}{'Units/day':>11}{'Revenue/day':>13}"
          f"{'Avg price':>11}")
    for row in result["table"]:
        print(f"{row['period']:<28}{row['days']:>6}"
              f"{row['units_per_day']:>11.2f}{row['revenue_per_day']:>13.2f}"
              f"{row['avg_price']:>11.2f}")
    if result["control"]:
        c = result["control"]
        print(f"Control {c['product']}: units/day "
              f"{c['units_change_pct']:+.1f}%, revenue/day "
              f"{c['revenue_change_pct']:+.1f}%")
    print(result["line"])
    # Experiment #2 (placebo): Sugar 1kg, no price change.
    result2 = price_change_effect_2(clean)
    if result2["status"] == "ok":
        print(result2["line"])
