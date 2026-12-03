#!/usr/bin/env python3
"""04_extract_trades.py — Extract "Representative Trade Names" per chapter.

What it does
------------
Parses every chapter ``.nxml`` file of the extracted LiverTox book (LitArch
snapshot, NBK547852) and extracts the list of representative trade names
from the PRODUCT INFORMATION section of each chapter.

Rules (reverse-engineered from the reference data)
---------------------------------------------------
* Find the ``PRODUCT INFORMATION`` section.  The trade names start after
  the ``<p>`` whose ``<bold>`` reads ``REPRESENTATIVE TRADE NAMES``
  (the bold text may carry a leading space) and run until the next ``<p>``
  containing any ``<bold>`` (usually ``DRUG CLASS``).  Paragraphs inside
  a ``<boxed-text>`` count as well (some chapters put the whole block
  there, e.g. Cetirizine, Atazanavir).
* Per paragraph: split on the FIRST dash that is surrounded by spaces
  (`` – ``, `` — `` or `` - ``) and take the part after it — the part
  before is the generic/drug name.  A dash without a space before it is
  NOT a separator (Linerixibat: ``Linerixibat– Lynavoy`` stays one name),
  and hyphens inside names (``Deca-Durabolin``) are untouched.
  If there is no such dash, the whole paragraph is one trade name
  (e.g. ``Herbalife®`` -> ``Herbalife``).
* Strip parentheticals ``(...)`` AND square brackets ``[...]`` BEFORE
  splitting (e.g. ``NebuPent [Aerosol]`` -> ``NebuPent``; the Umbralisib
  note ``[On June 1, 2022, ...]`` contains commas, so it must go before
  the comma split).  Then split the remainder on commas, semicolons and
  `` and `` (Nicotine: ``Nicorette ; Habitrol ; Nicotrol``; Tara Flour:
  ``Daily Harvest’s French Lentil and Leek Crumbles``).  Strip ``®`` /
  ``™`` from each item and strip whitespace.  Drop items that are exactly
  ``Generic``, ``Various Trade Names``, ``In Combination`` or
  ``Combination Products`` / ``Combination Product`` (case-insensitive),
  and drop empties.  Do NOT split on ``/`` (``Zyrtec®/Generic`` ->
  ``Zyrtec/Generic``).
* Duplicate names within a chapter are dropped, keeping the first
  occurrence (Aprepitant lists Emend twice; the reference lists it once).
* Chapters with no surviving names are absent from the output
  (e.g. Melatonin, Acetaminophen, Chamomile).

NBK mapping
------------
The chapter XML files contain no NBK id. Titles are resolved to NBK ids via
NCBI E-utilities (``LiverTox[Book]`` esearch + batched esummary; the
``RID`` field is the NBK id), cached in ``<data-dir>/nbk_map.json``.
(Same mapping as 02_extract_scores.py.)

Inputs
------
- ``--book-dir``: extracted book directory (default: ``./data/livertox_NBK547852``,
  falling back to ``/tmp/livertox_book/livertox_NBK547852``).
- ``--data-dir``: directory holding/creating the ``nbk_map.json`` cache.
- ``--nbk-map``: optional pre-built JSON mapping title -> NBK id.

Outputs
-------
- JSON dict ``NBK -> [trade names]`` (document order, one entry per chapter
  that has at least one trade name).

Usage
-----
    python3 04_extract_trades.py [--book-dir DIR] [--data-dir DIR] [--out FILE]

Verification status
-------------------
VERIFIED 2026-12-04 against ``livertox_trades.json``: 0 diffs over all
1,100 chapters and 1,418 trade names. Spot-checks: Atorvastatin includes
Lipitor, Acyclovir includes Zovirax, Warfarin includes Coumadin,
Clopidogrel includes Plavix, Fluoxetine includes Prozac, Sertraline
includes Zoloft.
"""

import argparse
import glob
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "Muse-LiverTox-pipeline/1.0 (research)"
ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
ESUMMARY_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"

DASH_RE = re.compile(r"\s[–—-]\s")   # dash surrounded by spaces (the separator)
PAREN_RE = re.compile(r"\([^)]*\)")    # one parenthetical (applied repeatedly)
BRACKET_RE = re.compile(r"\[[^\]]*\]")  # one [...] note (applied repeatedly)
SPLIT_RE = re.compile(r"[,;]|\s+and\s+")
DROP = {"generic", "various trade names", "in combination",
        "combination products", "combination product"}


def http_get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_nbk_map():
    """Fetch {Bookshelf title: NBK id} for every LiverTox chapter via E-utilities."""
    query = urllib.parse.urlencode(
        {"db": "books", "term": "LiverTox[Book]", "retmax": "20000"})
    data = http_get(f"{ESEARCH_URL}?{query}").decode("utf-8", "replace")
    ids = re.findall(r"<Id>(\d+)</Id>", data)
    if not ids:
        raise RuntimeError("E-utilities esearch returned no ids for LiverTox[Book]")
    chapters = {}
    for i in range(0, len(ids), 400):
        batch = ",".join(ids[i:i + 400])
        query = urllib.parse.urlencode({"db": "books", "id": batch})
        xml = http_get(f"{ESUMMARY_URL}?{query}").decode("utf-8", "replace")
        root = ET.fromstring(xml)
        for doc in root.findall("DocSum"):
            items = {}
            for item in doc.findall("Item"):
                items[item.get("Name")] = (item.text or "")
            if items.get("RType") == "chapter" and items.get("RID"):
                chapters[items.get("Title", "")] = items["RID"]
        time.sleep(0.34)  # stay under the 3 req/s E-utilities guideline
    return chapters


def load_nbk_map(data_dir, nbk_map_path=None):
    """Return {title: NBK}; use a cached file when present, else fetch live."""
    if nbk_map_path and os.path.exists(nbk_map_path):
        with open(nbk_map_path) as fh:
            return json.load(fh)
    cache = os.path.join(data_dir, "nbk_map.json")
    if os.path.exists(cache):
        with open(cache) as fh:
            return json.load(fh)
    print("Fetching NBK title map from NCBI E-utilities ...", file=sys.stderr)
    mapping = fetch_nbk_map()
    os.makedirs(data_dir, exist_ok=True)
    with open(cache, "w") as fh:
        json.dump(mapping, fh, indent=1, sort_keys=True)
    return mapping


def resolve_nbk(xml_title, mapping):
    """Resolve an .nxml title to an NBK id (exact match, else unique ': ' prefix)."""
    if xml_title in mapping:
        return mapping[xml_title], xml_title
    cands = [(t, n) for t, n in mapping.items()
             if t.startswith(xml_title + ": ")]
    if len(cands) == 1:
        return cands[0][1], cands[0][0]
    return None, None


def chapter_title_and_nbk(path, mapping):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return None
    book_part = root.find("book-part")
    if book_part is None:
        return None
    title_el = book_part.find("book-part-meta/title-group/title")
    if title_el is None or not (title_el.text or "").strip():
        return None
    xml_title = title_el.text.strip()
    nbk, live_title = resolve_nbk(xml_title, mapping)
    if nbk is None:
        return None
    return nbk, live_title, xml_title, book_part


def product_info_section(book_part):
    """The first section titled 'PRODUCT INFORMATION' (any depth)."""
    for sec in book_part.iter("sec"):
        if (sec.findtext("title") or "").strip() == "PRODUCT INFORMATION":
            return sec
    return None


def para_text(p):
    return re.sub(r"\s+", " ", " ".join(p.itertext())).strip()


def extract_trades(book_part):
    """Return the list of trade names for one chapter (may be empty)."""
    sec = product_info_section(book_part)
    if sec is None:
        return []
    paras = list(sec.iter("p"))
    # Find the header paragraph (bold 'REPRESENTATIVE TRADE NAMES').
    start = None
    for i, p in enumerate(paras):
        for b in p.iter("bold"):
            if (b.text or "").strip() == "REPRESENTATIVE TRADE NAMES":
                start = i
                break
        if start is not None:
            break
    if start is None:
        return []
    names = []
    for p in paras[start + 1:]:
        if any(True for _ in p.iter("bold")):
            break  # next bold paragraph (usually DRUG CLASS) ends the block
        text = para_text(p)
        if not text:
            continue
        m = DASH_RE.search(text)
        after = text[m.end():] if m else text
        # Strip parentheticals and [...] notes before splitting (they may
        # contain commas, e.g. Umbralisib's "[On June 1, 2022, ...]").
        for rx in (PAREN_RE, BRACKET_RE):
            while True:
                after, n = rx.subn("", after)
                if n == 0:
                    break
        for item in SPLIT_RE.split(after):
            item = item.replace("®", "").replace("™", "").strip()
            item = re.sub(r"\s+", " ", item)
            if not item or item.lower() in DROP:
                continue
            if item not in names:  # de-duplicate, keep first occurrence
                names.append(item)
    return names


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Extract LiverTox representative trade names from chapter XML.")
    ap.add_argument("--book-dir", default=None,
                    help="Extracted book dir (default: ./data/livertox_NBK547852, "
                         "else /tmp/livertox_book/livertox_NBK547852).")
    ap.add_argument("--data-dir", default="./data",
                    help="Dir for the nbk_map.json cache (default ./data).")
    ap.add_argument("--nbk-map", default=None,
                    help="Optional pre-built title->NBK JSON.")
    ap.add_argument("--out", default="./data/livertox_trades.json",
                    help="Output JSON path.")
    args = ap.parse_args(argv)

    book_dir = args.book_dir
    if book_dir is None:
        for cand in ("./data/livertox_NBK547852",
                     "/tmp/livertox_book/livertox_NBK547852"):
            if os.path.isdir(cand):
                book_dir = cand
                break
    if not book_dir or not os.path.isdir(book_dir):
        print(f"ERROR: book directory not found: {book_dir or '(none)'}.\n"
              "Extract livertox_NBK547852.tar.gz first (see 01_fetch_litarch.py).",
              file=sys.stderr)
        return 2

    try:
        mapping = load_nbk_map(args.data_dir, args.nbk_map)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: could not obtain the NBK title map: {exc}", file=sys.stderr)
        return 2

    out = {}
    n_files = 0
    for path in sorted(glob.glob(os.path.join(book_dir, "*.nxml"))):
        n_files += 1
        got = chapter_title_and_nbk(path, mapping)
        if got is None:
            continue  # front matter / unmapped file
        nbk, live_title, xml_title, book_part = got
        names = extract_trades(book_part)
        if names:
            out[nbk] = names

    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True, ensure_ascii=False)

    n_names = sum(len(v) for v in out.values())
    print(f"Parsed {n_files} .nxml files; mapped {len(out)} chapters with trade names.")
    print(f"Total trade names: {n_names}.")
    print(f"Wrote {args.out} ({len(out)} chapters).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
