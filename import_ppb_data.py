"""
Loads scraped PPB register snapshots into the Drug table.

Each snapshot is one copy of the register, labelled with the month it was
copied (YYYY-MM). A product's last_seen is the newest snapshot it appears
in, and its details come from that newest snapshot.

Usage:
    python3 import_ppb_data.py [--rebuild] FILE:YYYY-MM [FILE:YYYY-MM ...]

Example:
    python3 import_ppb_data.py --rebuild ppb_drug_register.csv:2026-09 big_registrationdate_desc.csv:2026-12

--rebuild first deletes every drug, so the table is rebuilt from the
snapshots alone. It refuses to run if any report points at a drug.
"""

import argparse
import csv
import re
import sys

from sqlalchemy import func

from app import create_app
from app.extensions import db
from app.models.drug import Drug
from app.models.report import Report

# Maps CSV column names (from the scraper) to Drug model fields
FIELD_MAP = {
    "Product Registration No": "registration_number",
    "Product Trade Name": "trade_name",
    "Inn Of Api": "active_ingredient",
    "Dosage Form Name": "dosage_form",
    "Country of Origin": "country_of_origin",
    "Mah Company Name": "manufacturer",
    "Date of Expiry": "registration_expiry",
}

LABEL_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def clean_number(value):
    """Registration numbers must not contain any whitespace (some had hidden line breaks)."""
    return "".join((value or "").split())


def clean_text(value):
    """Collapse runs of whitespace (including line breaks) to single spaces."""
    return " ".join((value or "").split())


def parse_snapshot_args(items):
    """Turn ['file.csv:2026-09', ...] into [(path, label), ...], oldest first."""
    snapshots = []
    for item in items:
        path, separator, label = item.rpartition(":")
        if not separator or not path or not LABEL_PATTERN.match(label):
            sys.exit(f"'{item}' must look like FILE:YYYY-MM, for example ppb_drug_register.csv:2026-09")
        snapshots.append((path, label))
    # oldest first, so a newer snapshot's details overwrite an older one's
    return sorted(snapshots, key=lambda snapshot: snapshot[1])


def import_snapshot(path, label):
    """Load one snapshot into the table. Returns (added, updated, skipped)."""
    existing = {drug.registration_number: drug for drug in Drug.query.all()}
    added = updated = skipped = 0

    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            number = clean_number(row.get("Product Registration No"))
            if not number:
                skipped += 1
                continue

            details = {
                field: clean_text(row.get(column))
                for column, field in FIELD_MAP.items()
                if field != "registration_number"
            }

            drug = existing.get(number)
            if drug is None:
                drug = Drug(registration_number=number, last_seen=label, **details)
                db.session.add(drug)
                existing[number] = drug
                added += 1
            else:
                if label >= (drug.last_seen or ""):
                    for field, value in details.items():
                        setattr(drug, field, value)
                    drug.last_seen = label
                updated += 1

    db.session.commit()
    return added, updated, skipped


def main():
    parser = argparse.ArgumentParser(description="Import PPB register snapshots.")
    parser.add_argument("snapshots", nargs="+", help="FILE:YYYY-MM (one per snapshot)")
    parser.add_argument("--rebuild", action="store_true",
                        help="delete all existing drugs first")
    args = parser.parse_args()

    snapshots = parse_snapshot_args(args.snapshots)

    app = create_app()
    with app.app_context():
        if args.rebuild:
            if Report.query.filter(Report.drug_id.isnot(None)).count():
                sys.exit("Some reports point at drugs, so --rebuild would break them. Stopping.")
            removed = Drug.query.delete()
            db.session.commit()
            print(f"Removed {removed} existing drugs")

        for path, label in snapshots:
            added, updated, skipped = import_snapshot(path, label)
            print(f"{path} ({label}): {added} added, {updated} updated, "
                  f"{skipped} skipped (no registration number)")

        print()
        print("Drugs in the database:", Drug.query.count())
        counts = (
            db.session.query(Drug.last_seen, func.count(Drug.id))
            .group_by(Drug.last_seen)
            .order_by(Drug.last_seen)
            .all()
        )
        for label, count in counts:
            print(f"  last seen {label}: {count}")


if __name__ == "__main__":
    main()