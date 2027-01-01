# Match messy column names to the roles we understand.
import re
from rapidfuzz import fuzz

# The roles the system understands.
ROLES = ["date", "product", "city", "quantity", "unit_price", "amount",
         "bill_no", "customer", "cost_price"]

# Synonym dictionary: Hindi + English + common typos for each role.
SYNONYMS = {
    "date": ["date", "tarikh", "tareekh", "tarik", "tithi", "तारीख", "din", "day", "dt", "bill date",
             "sale date", "दिनांक", "invoice date", "transaction date"],
    "product": ["product", "item", "maal", "saman", "samaan", "cheez", "उत्पाद", "vastu", "name",
                "product name", "item name", "चीज़", "item description", "sku"],
    "city": ["city", "sheher", "shahar", "gaon", "branch", "store", "dukaan", "शहर", "place", "location", "town", "nagar",
             "शहर का नाम"],
    "quantity": ["qty", "quantity", "matra", "maatra", "piece", "pieces", "मात्रा", "qnty", "quntity",
                 "qt", "units", "nos", "count", "qty sold", "units sold"],
    "unit_price": ["price", "rate", "daam", "bhav", "bhaav", "unit price", "per unit", "mrp", "kimat",
                   "कीमत", "unit rate", "selling price", "sale price"],
    "amount": ["amount", "total", "amt", "rakam", "raqam", "kul rakam", "paisa", "paise", "jod", "amt rs", "seles", "sales", "rupees",
               "rashi", "रकम", "बिक्री", "बिकरी", "total amount", "bill amount",
               "value", "rs", "inr", "net amount", "line total"],
    "bill_no": ["bill no", "bill", "billno", "invoice", "receipt",
                "bill number", "बिल नंबर", "invoice no", "bill id",
                "invoice number", "order id"],
    "customer": ["customer", "grahak", "ग्राहक", "buyer", "client", "cust",
                 "customer name", "party name"],
    "cost_price": ["cost price", "cost", "lagat", "laagat", "kharid daam", "khareed", "purchase price", "buy price",
                   "लागत", "kharid", "purchase rate"],
}


def normalise_header(header):
    # Lowercase, strip spaces, remove punctuation and brackets.
    text = str(header).lower().strip()
    text = re.sub(r"[.\(\)\[\]\{\}_\-/]+", " ", text)
    return " ".join(text.split())


def map_columns(columns):
    # Returns (mapping, maybe_list, unknown_list).
    # mapping: {original column name: role or None}
    # maybe_list: [(column, best role, score)] for scores 60-80, user should confirm
    # unknown_list: columns we could not match at all, kept as-is, never dropped
    mapping = {}
    maybe_list = []
    unknown_list = []
    used_roles = set()
    for col in columns:
        clean = normalise_header(col)
        # First try the synonym dictionary (exact match after cleaning).
        found = None
        for role, words in SYNONYMS.items():
            if clean in [normalise_header(w) for w in words]:
                found = role
                break
        if found is None:
            # No dictionary hit, so try fuzzy matching against known words.
            best_role, best_score = None, 0
            for role, words in SYNONYMS.items():
                for word in words:
                    score = fuzz.token_sort_ratio(clean, normalise_header(word))
                    if score > best_score:
                        best_role, best_score = role, score
            if best_score >= 80:
                found = best_role  # confident, map it automatically
            elif best_score >= 60:
                maybe_list.append((col, best_role, best_score))
            else:
                unknown_list.append(col)
        # One column cannot take a role another column already has.
        if found is not None and found in used_roles:
            maybe_list.append((col, found, 0))
            found = None
        if found is not None:
            used_roles.add(found)
        mapping[col] = found
    return mapping, maybe_list, unknown_list
