# Parse dates written in any shape a shopkeeper uses.
from datetime import datetime, timedelta

# Hindi month names to month numbers.
HINDI_MONTHS = {
    "जनवरी": 1, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6,
    "जुलाई": 7, "अगस्त": 8, "सितंबर": 9, "अक्टूबर": 10, "नवंबर": 11, "दिसंबर": 12,
}

# Excel counts days from 30 Dec 1899.
EXCEL_ORIGIN = datetime(1899, 12, 30)


def parse_date(value):
    # Returns (date or None, note).
    # Note is "ok", "ambiguous", "serial", "unreadable" or "missing".
    if value is None:
        return None, "missing"
    if isinstance(value, str) and value.strip() == "":
        return None, "missing"
    # A real date object needs no work.
    if isinstance(value, datetime):
        return value.date(), "ok"
    # A plain number is probably an Excel serial date.
    if isinstance(value, (int, float)) and 30000 <= value <= 80000:
        return (EXCEL_ORIGIN + timedelta(days=int(value))).date(), "serial"
    text = str(value).strip()
    # A number written as text (e.g. "45954") is also an Excel serial date.
    if text.replace(".0", "").isdigit():
        serial = int(float(text))
        if 30000 <= serial <= 80000:
            return (EXCEL_ORIGIN + timedelta(days=serial)).date(), "serial"
    # Replace Hindi month names with numbers so strptime can read them.
    for hindi, number in HINDI_MONTHS.items():
        if hindi in text:
            text = text.replace(hindi, str(number))
            break
    # Try the formats a shopkeeper actually uses.
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S",
                "%d-%b-%Y", "%d %b %y", "%d/%m/%y", "%d-%b-%y", "%d %B %Y",
                "%d-%m-%y", "%d %m %Y", "%d %m, %Y", "%d.%m.%Y",
                "%d %b. %Y"):
        try:
            parsed = datetime.strptime(text, fmt)
            # Day-first is the Indian default. If the day is 12 or less,
            # the date could also be read the other way, so we flag it.
            if fmt in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%Y") and parsed.day <= 12:
                return parsed.date(), "ambiguous"
            return parsed.date(), "ok"
        except ValueError:
            continue
    # Nothing matched, so we do not guess a date.
    return None, "unreadable"
