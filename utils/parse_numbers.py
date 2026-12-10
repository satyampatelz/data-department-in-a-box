# Parse rupee amounts written in any shape a shopkeeper uses.
import math
import re

# Words that mean "missing" in a shop file.
MISSING_WORDS = {"", "na", "n/a", "n.a.", "-", "--", "—", "nil", "none", "null"}


def clean_number(value):
    # Returns (number or None, note).
    # Note is "ok", "interpreted", "missing" or "bad".
    # Empty or missing words are not numbers. We never invent a number.
    if value is None:
        return None, "missing"
    if isinstance(value, bool):
        return None, "bad"  # True/False is not a rupee amount
    if isinstance(value, (int, float)):
        if math.isnan(value):
            return None, "missing"
        if not math.isfinite(value):
            return None, "bad"
        return float(value), "ok"  # already a number, nothing to do
    text = str(value).strip()
    if text.lower() in MISSING_WORDS:
        return None, "missing"
    # Accounting negative: (1,200) means -1200.
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    # Words like "1.5 lakh" or "2.3k" are a guess, so we log them as "interpreted".
    interpreted = False
    text = text.lower()  # lowercase first, so "Rs" and "rs" are the same
    # Bills often end with words: "500 rupees only" means 500.
    for _ in range(2):
        text = re.sub(r"\s*(rupees?|only)\s*$", "", text)
    multiplier = 1
    if "lakh" in text or text.strip().endswith("l"):
        multiplier = 100000
        text = re.sub(r"(lakh|l)\s*$", "", text)
        interpreted = True
    elif text.strip().endswith("k"):
        multiplier = 1000
        text = re.sub(r"k\s*$", "", text)
        interpreted = True
    # Remove rupee signs and words. "Rs." first, then "Rs" — the other
    # way round leaves a stray dot ("Rs. 500" -> ". 500"), which float()
    # cannot read. That was a real bug: "Rs. 1,250.50" came back "bad".
    text = text.replace("₹", "").replace("rs.", "").replace("rs", "")
    text = text.replace("inr", "").replace("/-", "")
    # Remove commas (Indian grouping like 1,23,456 works the same as 123,456).
    text = text.replace(",", "").strip()
    try:
        number = float(text) * multiplier
    except ValueError:
        return None, "bad"  # could not read it, keep it missing
    if not math.isfinite(number):
        return None, "bad"  # "nan" and "inf" are not shop amounts
    if negative:
        number = -number
    return number, ("interpreted" if interpreted else "ok")


def clean_quantity(value):
    # Quantity may carry a unit: "5 kg" means 5. Strip the unit, keep the number.
    if isinstance(value, str):
        text = value.strip()
        # Remove a trailing unit word like kg, g, litre, pcs, pack.
        text = re.sub(r"\s*(kg|g|gm|litre|ltr|l|packets?|pieces?|boxes|box|"
                      r"bottles?|pcs|pc|pack|pkt)\.?\s*$",
                      "", text, flags=re.IGNORECASE)
        return clean_number(text)
    return clean_number(value)
