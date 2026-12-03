#!/usr/bin/env python3
"""01_fetch_litarch.py — Download the LiverTox book snapshot from NCBI LitArch.

What it does
------------
Fetches the LitArch file list (https://ftp.ncbi.nlm.nih.gov/pub/litarch/file_list.csv),
finds the row for ``livertox_NBK547852.tar.gz``, prints the book's last-updated
timestamp, and downloads the tarball into the data directory.

Inputs
------
- LitArch file list CSV (fetched live with urllib; no API key needed).

Outputs
-------
- ``<data-dir>/livertox_NBK547852.tar.gz`` (196 MB). The download is skipped when
  a file of the expected size already exists in the data directory, and skipped
  entirely with ``--check-only``.

Usage
-----
    python3 01_fetch_litarch.py [--data-dir DIR] [--check-only] [--force]

Verification status
-------------------
Verified 2026-12-04 from this sandbox: the CSV fetch works, the LiverTox row is
found (``29/31/livertox_NBK547852.tar.gz``, last updated 2026-12-01 02:41:02),
and the existing 196 MB tarball is recognised by size so no re-download happens.
"""

import argparse
import csv
import io
import os
import sys
import urllib.request

FILE_LIST_URL = "https://ftp.ncbi.nlm.nih.gov/pub/litarch/file_list.csv"
TARBALL_NAME = "livertox_NBK547852.tar.gz"
USER_AGENT = "Muse-LiverTox-pipeline/1.0 (research; contact: livertox snapshot fetch)"


def fetch_file_list(url=FILE_LIST_URL):
    """Return the LitArch file-list CSV as text."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read().decode("utf-8", errors="replace")


def find_row(csv_text, filename=TARBALL_NAME):
    """Return the CSV row dict for the tarball, or None."""
    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        if (row.get("File") or "").strip().endswith(filename):
            return row
    return None


def remote_size(url):
    """Return the Content-Length of the tarball (HEAD request), or None."""
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            length = resp.headers.get("Content-Length")
            return int(length) if length else None
    except Exception:
        return None


def download(url, dest, chunk=1024 * 256):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    total = 0
    with urllib.request.urlopen(req, timeout=300) as resp, open(dest, "wb") as fh:
        while True:
            data = resp.read(chunk)
            if not data:
                break
            fh.write(data)
            total += len(data)
    return total


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Download the LiverTox LitArch tarball (NBK547852)."
    )
    ap.add_argument("--data-dir", default="./data",
                    help="Directory to store the tarball (default ./data).")
    ap.add_argument("--file-list-url", default=FILE_LIST_URL,
                    help="LitArch file_list.csv URL.")
    ap.add_argument("--check-only", action="store_true",
                    help="Only fetch the CSV and print the LiverTox row; do not download.")
    ap.add_argument("--force", action="store_true",
                    help="Download even if the tarball already exists.")
    args = ap.parse_args(argv)

    print(f"Fetching {args.file_list_url} ...")
    try:
        csv_text = fetch_file_list(args.file_list_url)
    except Exception as exc:  # noqa: BLE001 - report cleanly, no traceback
        print(f"ERROR: could not fetch the LitArch file list: {exc}", file=sys.stderr)
        return 2
    row = find_row(csv_text)
    if row is None:
        print(f"ERROR: {TARBALL_NAME} not found in the LitArch file list.",
              file=sys.stderr)
        return 2

    path = (row.get("File") or "").strip()
    last_updated = (row.get("Last Updated (YYYY-MM-DD HH:MM:SS)") or "").strip()
    accession = (row.get("Accession ID") or "").strip()
    print(f"Found: {path}")
    print(f"Title: {(row.get('Title') or '').strip()}")
    print(f"Accession: {accession}")
    print(f"Last updated: {last_updated}")

    if args.check_only:
        print("Check-only mode: not downloading.")
        return 0

    os.makedirs(args.data_dir, exist_ok=True)
    dest = os.path.join(args.data_dir, TARBALL_NAME)
    url = f"https://ftp.ncbi.nlm.nih.gov/pub/litarch/{path}"
    if os.path.exists(dest) and not args.force:
        # Skip the download when the local file already has the expected
        # size (Content-Length from a HEAD request on the tarball URL).
        expected = remote_size(url)
        size = os.path.getsize(dest)
        if expected is not None and size == expected:
            print(f"Already present: {dest} ({size:,} bytes, matches remote "
                  f"size); skipping download.")
            print(f"Summary: {TARBALL_NAME} last updated {last_updated}; "
                  f"local copy {size:,} bytes, download skipped.")
            return 0
        if expected is None and size > 100 * 1024 * 1024:
            print(f"Already present: {dest} ({size:,} bytes; remote size "
                  "unknown); skipping download.")
            print(f"Summary: {TARBALL_NAME} last updated {last_updated}; "
                  f"local copy {size:,} bytes, download skipped.")
            return 0
        print(f"Existing file {dest} ({size:,} bytes) does not match the "
              f"expected size ({expected}); re-downloading.")
    print(f"Downloading {url} -> {dest} ...")
    try:
        total = download(url, dest)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: download failed: {exc}", file=sys.stderr)
        return 2
    print(f"Downloaded {total:,} bytes to {dest}.")
    print(f"Summary: {TARBALL_NAME} last updated {last_updated}; "
          f"downloaded {total:,} bytes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
