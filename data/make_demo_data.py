# Make the demo file: a fictional kirana shop file with 11 planted messes.
# All numbers are invented for the demo. No real shop, no real people.
import json
import random
from datetime import date, timedelta

import pandas as pd

random.seed(42)

# The shop: 25 products with selling price and cost price (v2 D1: Cost Price column).
PRODUCTS = [
    ("Aata 10kg", 450, 400), ("Sugar 1kg", 45, 38), ("Chawal 5kg", 280, 240),
    ("Mustard Oil 1L", 180, 155), ("Tea 250g", 140, 115), ("Soap 100g", 28, 22),
    ("Biscuits 200g", 35, 28), ("Toor Dal 1kg", 150, 125), ("Salt 1kg", 30, 24),
    ("Moong Dal 1kg", 120, 100), ("Chana Dal 1kg", 95, 78), ("Maida 1kg", 42, 35),
    ("Besan 1kg", 65, 52), ("Rice 1kg", 55, 46), ("Wheat Flour 5kg", 230, 195),
    ("Cooking Oil 1L", 160, 135), ("Ghee 500ml", 320, 270),
    ("Milk Powder 500g", 210, 175), ("Noodles 200g", 45, 36),
    ("Shampoo 100ml", 85, 65), ("Toothpaste 100g", 95, 72),
    ("Detergent 1kg", 110, 88), ("Matchbox", 10, 7), ("Candles", 25, 18),
    ("Jaggery 1kg", 70, 55),
]
# Staples sell more often than the rest.
WEIGHTS = [10, 10, 8, 7, 5, 5, 5, 6, 8, 4, 4, 4, 4, 4, 5, 5, 3, 3, 4, 3, 3, 4, 2, 2, 3]

CITIES = ["Patna", "Gaya", "Muzaffarpur"]
CITY_WEIGHTS = [0.5, 0.3, 0.2]

START = date(2026, 8, 1)
END = date(2026, 11, 30)
DIWALI_DAYS = {date(2026, 11, 6), date(2026, 11, 7), date(2026, 11, 8)}
STOCK_OUT_FROM = date(2026, 11, 15)  # Sugar stock hits 0 in Patna (mess 9)
PRICE_RISE_FROM = date(2026, 10, 1)  # Mustard oil +10% from 1 Oct (v2 D4)


def _random_day():
    # A random day between 1 Aug and 30 Nov 2026.
    days = (END - START).days
    return START + timedelta(days=random.randint(0, days))


def _pick_product(city, day, used):
    # Pick a product. Sugar is never sold in Patna after 15 Nov: stock is over.
    # A bill never has the same product twice.
    name, price, cost = random.choices(PRODUCTS, weights=WEIGHTS)[0]
    while ((city == "Patna" and day >= STOCK_OUT_FROM and name == "Sugar 1kg")
           or name in used):
        name, price, cost = random.choices(PRODUCTS, weights=WEIGHTS)[0]
    # Mustard oil costs 10% more from 1 Oct (v2 D4).
    if name == "Mustard Oil 1L" and day >= PRICE_RISE_FROM:
        price = 198
    return name, price, cost


def build_base_rows():
    # Build clean rows first. Messes are planted afterwards.
    rows = []
    bill_no = 0
    while len(rows) < 465:
        bill_no += 1
        day = _random_day()
        city = random.choices(CITIES, weights=CITY_WEIGHTS)[0]
        # v2 D2: about 35% of bills have 2-4 product rows under the same Bill No.
        roll = random.random()
        items = 1 if roll < 0.65 else (2 if roll < 0.85 else (3 if roll < 0.95 else 4))
        used = set()
        for _ in range(items):
            name, price, cost = _pick_product(city, day, used)
            used.add(name)
            qty = random.randint(1, 5)
            # Mess 10: mustard oil sells 3x in Diwali week. It is a festival, not a problem.
            if name == "Mustard Oil 1L" and day in DIWALI_DAYS:
                qty = qty * 3
            rows.append({
                "Date": day, "Bill No": f"B{bill_no:03d}", "Product": name,
                "City": city, "Qty": qty, "Price": price,
                "Amount": qty * price, "Cost Price": cost,
                "Time": f"{random.randint(9, 20)}:{random.choice(['00', '15', '30', '45'])}",
            })
            if len(rows) >= 465:
                break
    # Mess 11: one single bulk bill of exactly Rs 45,000. One big bill, not a trend.
    rows.append({
        "Date": date(2026, 9, 20), "Bill No": "B-BULK", "Product": "Aata 10kg",
        "City": "Patna", "Qty": 100, "Price": 450, "Amount": 45000,
        "Cost Price": 400, "Time": "11:00",
    })
    return rows


def _to_serial(day):
    # Excel serial number: days since 30 Dec 1899.
    return (day - date(1899, 12, 30)).days


def plant_messes(rows):
    # Plant the messes. Returns ground truth (exact counts) for the tests.
    truth = {"duplicates": 12, "missing_city": 15, "missing_amount": 8,
             "missing_date": 5, "ambiguous_dates": ["05/06/2026", "03/04/2026",
                                                    "07/08/2026"],
             "city_forms": {"Patna": ["Patna", "PATNA", "Patna ", "patna",
                                      "पटना", "Patn a"],
                            "Gaya": ["Gaya", "GAYA", "gaya "],
                            "Muzaffarpur": ["Muzaffarpur", "MUZAFFARPUR",
                                            "Muzaffarpur ", "मुजफ्फरपुर"]},
             "stated_total": 845000, "bulk_bill_amount": 45000}
    n = len(rows)
    all_idx = list(range(n))

    # Mess 2: city spellings. Each city in several forms.
    patna_idx = [i for i in all_idx if rows[i]["City"] == "Patna"]
    gaya_idx = [i for i in all_idx if rows[i]["City"] == "Gaya"]
    muza_idx = [i for i in all_idx if rows[i]["City"] == "Muzaffarpur"]
    random.shuffle(patna_idx)
    random.shuffle(gaya_idx)
    random.shuffle(muza_idx)
    for i in patna_idx[:15]:
        rows[i]["City"] = "PATNA"
    for i in patna_idx[15:25]:
        rows[i]["City"] = "Patna "
    for i in patna_idx[25:35]:
        rows[i]["City"] = "patna"
    for i in patna_idx[35:43]:
        rows[i]["City"] = "पटना"
    for i in patna_idx[43:48]:
        rows[i]["City"] = "Patn a"
    for i in gaya_idx[:8]:
        rows[i]["City"] = "GAYA"
    for i in gaya_idx[8:14]:
        rows[i]["City"] = "gaya "
    for i in muza_idx[:8]:
        rows[i]["City"] = "MUZAFFARPUR"
    for i in muza_idx[8:14]:
        rows[i]["City"] = "Muzaffarpur "
    for i in muza_idx[14:19]:
        rows[i]["City"] = "मुजफ्फरपुर"

    # Mess 3: mixed date formats. Most rows stay "12-Nov-2026".
    random.shuffle(all_idx)
    for i in all_idx[:60]:
        rows[i]["Date"] = rows[i]["Date"].strftime("%d/%m/%Y")
    for i in all_idx[60:90]:
        rows[i]["Date"] = rows[i]["Date"].strftime("%Y-%m-%d")
    for i in all_idx[90:110]:
        rows[i]["Date"] = rows[i]["Date"].strftime("%d-%b-%y")
    for i in all_idx[110:130]:
        rows[i]["Date"] = _to_serial(rows[i]["Date"])
    for i in all_idx[130:150]:
        rows[i]["Date"] = rows[i]["Date"].strftime("%d-%b-%Y")
    # 3 dates that could be read two ways (05/06 = 5 June or 6 May). Flagged, not guessed.
    rows[all_idx[150]]["Date"] = "05/06/2026"
    rows[all_idx[151]]["Date"] = "03/04/2026"
    rows[all_idx[152]]["Date"] = "07/08/2026"

    # Mess 4: mixed amount formats.
    def _format_amount(amount):
        style = random.choice(["rupee", "decimal", "rs", "slash", "plain"])
        if style == "rupee":
            return f"₹{amount:,}"
        if style == "decimal":
            return f"{amount:,.2f}"
        if style == "rs":
            return f"Rs {amount}"
        if style == "slash":
            return f"{amount}/-"
        return str(amount)

    for i in all_idx[:180]:
        rows[i]["Amount"] = _format_amount(rows[i]["Amount"])

    # Mess 5: product name variants. Cheeni is Sugar, Atta is Aata.
    aata_idx = [i for i in all_idx if rows[i]["Product"] == "Aata 10kg"]
    sugar_idx = [i for i in all_idx if rows[i]["Product"] == "Sugar 1kg"]
    random.shuffle(aata_idx)
    random.shuffle(sugar_idx)
    for i in aata_idx[:12]:
        rows[i]["Product"] = "Atta 10 KG"
    for i in aata_idx[12:22]:
        rows[i]["Product"] = "aata 10kg"
    for i in sugar_idx[:15]:
        rows[i]["Product"] = "Cheeni 1kg"

    # Mess 7: mixed Qty types in the same column.
    for i in all_idx[:20]:
        rows[i]["Qty"] = f"{rows[i]['Qty']} kg"
    for i in all_idx[20:40]:
        rows[i]["Qty"] = float(rows[i]["Qty"])

    # Mess 6: missing values. These rows are never used for duplicates.
    # The bulk bill row is never blanked either.
    bulk_idx = len(rows) - 1
    missing_pool = [i for i in all_idx
                    if i not in all_idx[:180] and i != bulk_idx]
    random.shuffle(missing_pool)
    missing_rows = set()
    for i in missing_pool[:15]:
        rows[i]["City"] = ""
        missing_rows.add(i)
    for i in missing_pool[15:23]:
        rows[i]["Amount"] = ""
        missing_rows.add(i)
    for i in missing_pool[23:28]:
        rows[i]["Date"] = ""
        missing_rows.add(i)

    # Mess 1: 12 exact duplicate bills, copied after all other messes.
    # Only rows with complete data are copied, so the counts stay exact.
    candidates = [i for i in all_idx if i not in missing_rows
                  and rows[i]["Bill No"] != "B-BULK"]
    dup_idx = random.sample(candidates, 12)
    duplicates = [dict(rows[i]) for i in dup_idx]
    rows = rows + duplicates

    # Mess 8: a WRONG Total row at the bottom. The real total is different.
    # The Checker will catch this later. The Cleaner keeps it aside.
    rows.append({"Date": "", "Bill No": "", "Product": "TOTAL", "City": "",
                 "Qty": "", "Price": "", "Amount": 845000, "Cost Price": "",
                 "Time": ""})
    return rows, truth


def build_stock_sheet():
    # Stock sheet: product, city, stock quantity, reorder level.
    rows = []
    for name, _price, _cost in PRODUCTS:
        for city in CITIES:
            # Mess 9: Sugar stock is 0 in Patna from 15 Nov. Sales stopped, not demand.
            stock = 0 if (name == "Sugar 1kg" and city == "Patna") else random.randint(20, 200)
            rows.append({"Product": name, "City": city,
                         "Stock Qty": stock,
                         "Reorder Level": random.randint(20, 50)})
    return rows


if __name__ == "__main__":
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    rows = build_base_rows()
    rows, truth = plant_messes(rows)
    sales = pd.DataFrame(rows, columns=["Date", "Bill No", "Product", "City",
                                        "Qty", "Price", "Amount", "Cost Price",
                                        "Time"])
    stock = pd.DataFrame(build_stock_sheet(),
                         columns=["Product", "City", "Stock Qty", "Reorder Level"])
    out = os.path.join(here, "demo_shop_sales.xlsx")
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        sales.to_excel(writer, sheet_name="Sales", index=False)
        stock.to_excel(writer, sheet_name="Stock", index=False)
    with open(os.path.join(here, "demo_ground_truth.json"), "w") as f:
        json.dump(truth, f, indent=2, ensure_ascii=False)
    print(f"Wrote {out}")
    print(f"Sales rows: {len(sales)} (incl. 12 duplicates + 1 Total row)")
    print(f"Stock rows: {len(stock)}")
