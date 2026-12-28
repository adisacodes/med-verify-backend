"""
PPB Public Drug Register Scraper
---------------------------------
Copies the Pharmacy and Poisons Board's public product register
(products.pharmacyboardkenya.org) into a local CSV/JSON dataset.

How it works: the register is an xCrud table. The main page contains
hidden key/instance tokens; each later page is a POST to xcrud_ajax.php
with an offset (xcrud[start]), a page size (xcrud[limit]) and those
tokens, which rotate after every response.

Things learned the hard way:
- Asking for a page past the end does not return "empty": the server
  repeats the last page. So we stop when a page adds no new numbers.
- The register returns different row counts for different sort orders,
  so one view may not show every product. Take one big snapshot per sort
  order and combine them.
- Some registration numbers contain a hidden line break in the middle.
  We remove all whitespace from registration numbers.

Usage:
    python ppb_scraper.py
        default: sorted by registration date, 10 rows per request

    python ppb_scraper.py --orderby product_trade_name --order asc --page-size 4000 --out big_name_asc
        one big request in a chosen sort order, saved to big_name_asc.csv / .json
"""

import argparse
import csv
import json
import time

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://products.pharmacyboardkenya.org/ppb_admin/pages/public_view_retention_products.php"
PAGINATION_URL = "https://products.pharmacyboardkenya.org/ppb_admin/xcrud/xcrud_ajax.php"
TABLE = "tbl_vw_all_items_prims_gbt"

# Column names the register accepts for sorting (taken from its table headers)
SORT_COLUMNS = ["registrationdate", "product_registration_no", "product_trade_name", "expirly"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "X-Requested-With": "XMLHttpRequest",
}

RESULTS_PER_PAGE = 10
MAX_PAGES = 323
REQUEST_DELAY_SECONDS = 1.5
RETRIES = 3
REG_NO_COLUMN = "Product Registration No"


def extract_xcrud_tokens(html):
    """Pull the key/instance values out of a page's HTML (hidden inputs)."""
    soup = BeautifulSoup(html, "html.parser")

    key_input = soup.find("input", {"name": "key", "class": "xcrud-data"})
    instance_input = soup.find("input", {"name": "instance", "class": "xcrud-data"})

    key = key_input["value"] if key_input else None
    instance = instance_input["value"] if instance_input else None

    return key, instance


def parse_table(html):
    """Parse a page of the products table into a list of dicts."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    rows = table.find_all("tr")
    records = []

    # Strip sort-direction arrows so field names stay the same on every page
    headers = [
        th.get_text(strip=True).lstrip("↓↑").strip()
        for th in rows[0].find_all(["th", "td"])
    ]

    for row in rows[1:]:
        cells = [td.get_text() for td in row.find_all("td")]
        if not cells or len(cells) != len(headers):
            continue

        record = {}
        for header, text in zip(headers, cells):
            if header == REG_NO_COLUMN:
                # registration numbers must not contain any whitespace at all
                record[header] = "".join(text.split())
            else:
                # everything else: collapse runs of whitespace to single spaces
                record[header] = " ".join(text.split())
        records.append(record)

    return records


def fetch_tokens(session):
    """Load the main page just to get the first key/instance tokens."""
    resp = session.get(BASE_URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()

    key, instance = extract_xcrud_tokens(resp.text)
    if not key or not instance:
        raise RuntimeError(
            "Could not find key/instance in the page HTML. The site's "
            "structure may have changed - check View Page Source."
        )
    return key, instance


def fetch_page(session, offset, key, instance, orderby, order, page_size):
    """
    Fetch one page via the AJAX endpoint.
    Returns (records, next_key, next_instance); the tokens rotate, so the
    next request must use the fresh ones from this response.
    """
    payload = {
        "xcrud[key]": key,
        "xcrud[orderby]": f"{TABLE}.{orderby}",
        "xcrud[order]": order,
        "xcrud[start]": offset,
        "xcrud[limit]": page_size,
        "xcrud[instance]": instance,
        "xcrud[task]": "list",
        "xcrud[column]": "",
        "xcrud[phrase]": "",
    }

    resp = session.post(PAGINATION_URL, headers=HEADERS, data=payload, timeout=90)
    resp.raise_for_status()

    records = parse_table(resp.text)
    new_key, new_instance = extract_xcrud_tokens(resp.text)
    return records, new_key or key, new_instance or instance


def fetch_page_with_retry(session, offset, key, instance, orderby, order, page_size):
    """Try a page a few times before giving up."""
    for attempt in range(1, RETRIES + 1):
        try:
            return fetch_page(session, offset, key, instance, orderby, order, page_size)
        except requests.RequestException as error:
            print(f"  attempt {attempt}/{RETRIES} failed: {error}")
            if attempt == RETRIES:
                raise
            time.sleep(REQUEST_DELAY_SECONDS * 2)


def scrape_all(orderby, order, page_size=RESULTS_PER_PAGE, max_pages=MAX_PAGES):
    """
    Scrape page after page in the chosen sort order.
    Every page, including the first, goes through the AJAX endpoint so all
    pages are sorted the same way. Stops at an empty page, or at a page that
    brings no new registration number (the server repeats the last page
    when asked for a page past the end).
    """
    session = requests.Session()

    print("Loading the register page to get tokens...")
    key, instance = fetch_tokens(session)

    all_records = []
    seen = set()
    for page in range(1, max_pages + 1):
        offset = (page - 1) * page_size
        print(f"Fetching page {page} (offset {offset}, up to {page_size} rows)...")
        try:
            records, key, instance = fetch_page_with_retry(
                session, offset, key, instance, orderby, order, page_size
            )
        except requests.RequestException:
            print(f"Giving up at page {page}. Saving what was collected so far.")
            break

        if not records:
            print(f"No records on page {page} - stopping.")
            break

        numbers = {r.get(REG_NO_COLUMN, "") for r in records}
        if numbers <= seen:
            print(f"Page {page} only repeats rows already collected - stopping.")
            break

        all_records.extend(records)
        seen.update(numbers)
        time.sleep(REQUEST_DELAY_SECONDS)

    return all_records


def summarize(records):
    """Print how many rows and how many distinct registration numbers we got."""
    numbers = [r.get(REG_NO_COLUMN, "") for r in records]
    unique = {n for n in numbers if n}
    print()
    print(f"Rows scraped: {len(records)}")
    print(f"Unique registration numbers: {len(unique)}")
    print(f"Repeated rows: {len(records) - len(unique)}")


def save_to_csv(records, filename):
    if not records:
        print("No records to save.")
        return
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        writer.writeheader()
        writer.writerows(records)
    print(f"Saved {len(records)} records to {filename}")


def save_to_json(records, filename):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(records)} records to {filename}")


def main():
    parser = argparse.ArgumentParser(description="Scrape the PPB public drug register.")
    parser.add_argument("--orderby", choices=SORT_COLUMNS, default="registrationdate")
    parser.add_argument("--order", choices=["asc", "desc"], default="desc")
    parser.add_argument("--page-size", type=int, default=RESULTS_PER_PAGE,
                        help="rows per request (the register accepts large values)")
    parser.add_argument("--out", default="ppb_drug_register",
                        help="output file name without extension")
    parser.add_argument("--max-pages", type=int, default=MAX_PAGES)
    args = parser.parse_args()

    records = scrape_all(args.orderby, args.order, args.page_size, args.max_pages)
    summarize(records)
    save_to_csv(records, f"{args.out}.csv")
    save_to_json(records, f"{args.out}.json")


if __name__ == "__main__":
    main()