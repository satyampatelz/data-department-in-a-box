# Audit log: every change the Safai Agent makes is written here.
import csv
from datetime import datetime

# Columns of the audit log. One row = one change.
COLUMNS = ["when", "who", "what", "where", "old_value", "new_value",
           "why", "confidence", "rows_affected"]


class AuditLog:
    # Start with an empty log.
    def __init__(self):
        self.rows = []

    # Add one change to the log.
    def add(self, what, where, old_value, new_value, why, confidence,
            rows_affected=1, who="Safai Agent"):
        self.rows.append({
            "when": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "who": who,
            "what": what,
            "where": where,
            "old_value": str(old_value),
            "new_value": str(new_value),
            "why": why,
            "confidence": str(confidence),
            "rows_affected": int(rows_affected),
        })

    # Save the log as a CSV file.
    def save(self, path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(self.rows)

    # Read a saved log back.
    @staticmethod
    def load(path):
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
