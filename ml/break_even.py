# Break-even: how many reports a month cover the costs?
# The shop owner runs this on their own laptop, so the cost is Rs 0 and
# the break-even is 0 reports — it already pays for itself. This module
# is for the other side: if you SELL the report to shops, how many
# reports a month do you need before the month is in profit?
# One formula: reports needed = fixed monthly cost / (price - cost
# per report), rounded up. Below that number the month loses money.
import math

# Demo assumptions only — change them for your own shop or service.
# Price: Rs 99 per monthly report. Fixed cost: Rs 500/month (internet
# + electricity share for the laptop). Per-report cost: Rs 0 (the
# report runs offline on the laptop, no API bill on the free tier).
DEMO_PRICE_PER_REPORT = 99.0
DEMO_FIXED_COST_PER_MONTH = 500.0
DEMO_COST_PER_REPORT = 0.0
# One report per shop per month: reports needed = shops needed.
REPORTS_PER_SHOP_PER_MONTH = 1
# Profit shown at these report counts, so the answer is easy to read.
SHOW_VOLUMES = (5, 10, 20)


def break_even(fixed_cost=DEMO_FIXED_COST_PER_MONTH,
               price_per_report=DEMO_PRICE_PER_REPORT,
               variable_cost=DEMO_COST_PER_REPORT):
    # How many reports a month cover the fixed cost? Returns the count,
    # the profit at a few volumes, and one plain line.
    values = {"fixed_cost": fixed_cost, "price_per_report": price_per_report,
              "variable_cost": variable_cost}
    for name, value in values.items():
        if isinstance(value, bool) or not math.isfinite(value) or value < 0:
            return {"status": "invalid",
                    "reason": f"{name} must be a finite number, zero or more."}
    margin = price_per_report - variable_cost
    if margin <= 0:
        # Each report loses money (or makes nothing), so no count of
        # reports ever covers the fixed cost. Say so, do not guess.
        return {"status": "never",
                "reason": (f"Price ₹{price_per_report:.0f} is not above "
                           f"the ₹{variable_cost:.0f} cost of one report, "
                           "so no number of reports covers the fixed cost. "
                           "Raise the price or cut the per-report cost.")}
    # Fixed cost divided by the money each report keeps. Round up: a
    # part-report is not a report, and 5 reports still lose money.
    needed = math.ceil(fixed_cost / margin)
    table = []
    for count in SHOW_VOLUMES:
        # Profit = money kept from each report, minus the fixed cost.
        profit = count * margin - fixed_cost
        table.append({"reports_per_month": count,
                      "profit": round(profit, 2),
                      "status": "profit" if profit >= 0 else "loss"})
    line = (f"At ₹{price_per_report:.0f} per report and "
            f"₹{fixed_cost:.0f} fixed cost a month, you need "
            f"{needed} reports a month to break even "
            f"({needed} shop{'s' if needed != 1 else ''}, "
            f"one report each). At {SHOW_VOLUMES[1]} reports the month "
            f"makes ₹{table[1]['profit']:.0f}. "
            f"These are demo prices — put your real price and costs in.")
    return {"status": "ok", "fixed_cost": fixed_cost,
            "price_per_report": price_per_report,
            "variable_cost": variable_cost,
            "margin_per_report": margin,
            "reports_needed": needed,
            "shops_needed": math.ceil(needed / REPORTS_PER_SHOP_PER_MONTH),
            "table": table, "line": line}


# Run the break-even on the demo prices from the command line.
if __name__ == "__main__":
    result = break_even()
    if result["status"] != "ok":
        print(result["reason"])
    else:
        print(f"{'Reports/month':<15}{'Profit':>10}{'':>8}")
        for row in result["table"]:
            print(f"{row['reports_per_month']:<15}"
                  f"₹{row['profit']:>9.0f}  {row['status']}")
        print(result["line"])
