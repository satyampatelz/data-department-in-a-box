# Indian festival dates, for the forecast and the anomaly cause check.
# A day counts as a festival day if it is within 2 days of a festival date.
# Sales behave differently on festivals, so the model should know.
from datetime import date, datetime, timedelta

# Festival name -> exact dates, 2025 to 2027. Diwali moves every year.
FESTIVAL_DATES = {
    "Diwali": [date(2025, 10, 20), date(2026, 11, 8), date(2027, 10, 29)],
    "Holi": [date(2025, 3, 14), date(2026, 3, 3), date(2027, 3, 22)],
    "Eid": [date(2025, 3, 31), date(2026, 3, 20), date(2027, 3, 10),
            date(2025, 6, 7), date(2026, 5, 27), date(2027, 6, 16)],
    "Chhath": [date(2025, 10, 25), date(2025, 10, 26),
               date(2025, 10, 27), date(2025, 10, 28),
               date(2026, 11, 15), date(2026, 11, 16),
               date(2026, 11, 17), date(2026, 11, 18),
               date(2027, 11, 6), date(2027, 11, 7),
               date(2027, 11, 8), date(2027, 11, 9)],
    "Durga Puja": [date(2025, 10, 2), date(2026, 10, 20),
                   date(2027, 10, 12)],
}

# A day is a festival day if it is within 2 days of the festival itself.
WINDOW_DAYS = 2


def festival_name(day):
    # Return the festival name for this day, or None. Plain check, no guessing.
    if day is None:
        return None
    if isinstance(day, str):
        try:
            day = date.fromisoformat(day.strip()[:10])
        except ValueError:
            return None
    elif isinstance(day, datetime):
        day = day.date()
    elif hasattr(day, "date"):
        day = day.date()
    if not isinstance(day, date):
        return None
    for name, days in FESTIVAL_DATES.items():
        for fest in days:
            if abs((day - fest).days) <= WINDOW_DAYS:
                return name
    return None


def is_festival(day):
    # True if this day is in a festival week.
    return festival_name(day) is not None
