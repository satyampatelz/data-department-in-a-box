# Audit log: every change the Safai Agent makes is written here.
import csv
import os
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
        # A change cannot affect a negative or fractional number of rows.
        if isinstance(rows_affected, bool) or int(rows_affected) != rows_affected:
            raise ValueError("rows_affected must be a whole number")
        if rows_affected < 0:
            raise ValueError("rows_affected cannot be negative")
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
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(self.rows)

    # Read a saved log back.
    @staticmethod
    def load(path):
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != COLUMNS:
                raise ValueError("Audit log columns do not match the expected format")
            return list(reader)
