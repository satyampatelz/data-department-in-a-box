# Market basket analysis: which products sell together.
# "Customers who buy X also buy Y" — but only if it happened often enough
# to be a pattern. A pair that appeared twice is a coincidence, not a pattern.
import os
import sys

# Let this file run on its own: python ml/basket.py ...
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from agents.analyst import inr

# A pair counts only if it appeared in this many bills or more.
MIN_BILLS = 10
# A rule counts only if buyers of A also bought B this often.
MIN_CONFIDENCE = 0.3
# How many pairs to show, best first.
TOP_PAIRS = 10


def basket_analysis(clean, min_bills=MIN_BILLS, min_confidence=MIN_CONFIDENCE):
    # Bills are the baskets. One bill = the products bought together.
    # Single-item bills cannot show "bought together", so they are skipped.
    needed = {"bill_no", "product", "amount"}
    if not needed.issubset(clean.columns) or len(clean) == 0:
        return []
    if min_bills < 1 or not 0 <= min_confidence <= 1:
        return []
    # Blank bill numbers would join unrelated sales into one fake basket.
    clean = clean[clean["bill_no"].astype(str).str.strip() != ""].copy()
    clean = clean[clean["product"].astype(str).str.strip() != ""]
    if len(clean) == 0:
        return []
    bills = clean.groupby("bill_no")["product"].apply(
        lambda items: sorted(set(items))).tolist()
    total_bills = len(bills)
    multi = [b for b in bills if len(b) > 1]
    if len(multi) == 0:
        return []
    # Apriori: find the pairs that appear together often.
    from mlxtend.frequent_patterns import apriori, association_rules
    from mlxtend.preprocessing import TransactionEncoder

    encoder = TransactionEncoder()
    matrix = encoder.fit_transform(multi)
    frame = pd.DataFrame(matrix, columns=encoder.columns_)
    min_support = min_bills / total_bills
    frequent = apriori(frame, min_support=min_support, use_colnames=True)
    if len(frequent) == 0:
        return []
    rules = association_rules(frequent, metric="confidence",
                              min_threshold=min_confidence)
    # Pairs only: one product implies one other product.
    rules = rules[(rules["antecedents"].apply(len) == 1)
                  & (rules["consequents"].apply(len) == 1)]
    if len(rules) == 0:
        return []
    rules = rules.sort_values("lift", ascending=False).head(TOP_PAIRS)
    # How much money do the bills with both products bring?
    dated = clean.copy()
    pair_sales = {}
    for _, row in rules.iterrows():
        a = next(iter(row["antecedents"]))
        b = next(iter(row["consequents"]))
        key = tuple(sorted([a, b]))
        if key not in pair_sales:
            both = clean.groupby("bill_no")["product"].apply(
                lambda items: a in set(items) and b in set(items))
            bills_with_both = both[both].index
            pair_sales[key] = float(
                clean[clean["bill_no"].isin(bills_with_both)]["amount"].sum())
    out = []
    for _, row in rules.iterrows():
        a = next(iter(row["antecedents"]))
        b = next(iter(row["consequents"]))
        bills_together = int(round(row["support"] * total_bills))
        a_bills = int(round(row["antecedent support"] * total_bills))
        key = tuple(sorted([a, b]))
        out.append({
            "a": a, "b": b, "bills": bills_together,
            "support_pct": float(row["support"] * 100),
            "confidence_pct": float(row["confidence"] * 100),
            "a_bills": a_bills,
            "combined_sales": pair_sales[key],
            "lift": float(row["lift"]),
            "decision": (f"{a} + {b} — {bills_together} bills "
                         f"({row['confidence'] * 100:.0f}%). "
                         f"Dono ko saath rakho, combo offer lagao. Dono mil ke "
                         f"{inr(pair_sales[key])} ki sales dete hain."),
            "decision_en": (f"{a} + {b} sold together in "
                            f"{bills_together} bills "
                            f"({row['confidence'] * 100:.0f}% of {a} bills). "
                            "Keep them together and try a combo offer. "
                            f"Together they bring {inr(pair_sales[key])} "
                            "in sales."),
        })
    return out


# Run the basket analysis on a file from the command line.
if __name__ == "__main__":
    import sys
    from agents.cleaner import SafaiAgent
    from utils.file_reader import read_file

    path = sys.argv[1]
    data = read_file(path)
    clean = SafaiAgent().clean(data["main"])["cleaned"]
    pairs = basket_analysis(clean)
    print(f"{len(pairs)} pairs found.")
    for pair in pairs:
        print(f"{pair['a']} + {pair['b']}: {pair['bills']} bills, "
              f"confidence {pair['confidence_pct']:.0f}% "
              f"({pair['bills']} of {pair['a_bills']} {pair['a']} bills), "
              f"combined sales {inr(pair['combined_sales'])}")
