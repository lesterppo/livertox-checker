#!/usr/bin/env python3
"""02_extract_scores.py — Extract LiverTox likelihood scores from chapter XML.

What it does
------------
Parses every chapter ``.nxml`` file of the extracted LiverTox book (LitArch
snapshot, NBK547852) and extracts the hepatotoxicity likelihood score from the
first Hepatotoxicity section of each chapter.

Score rules (reverse-engineered from the reference data)
---------------------------------------------------------
* The score lives in a sentence of the form ``Likelihood score: X (text).``
  Only sentences whose text (case-insensitive) matches
  ``likelihood score`` followed by ``:`` or ``,`` count — i.e. the forms
  ``Likelihood score: X (...)`` and ``Likelihood score, <drug>: X (...)``.
  REJECTED (the reference stores these chapters as ``null``):
  ``Likelihood score for <drug>: X`` ("for" qualifier),
  ``Likelihood scores: ...`` / ``Likelihood scores (...)`` (plural),
  ``Likelihood score (<qualifier>): X`` / ``Likelihood score [<qualifier>]``.
* The sentence is captured starting at the FIRST "likelihood score"
  occurrence within the current sentence (not necessarily the accepted
  one — cf. Ramipril, where the Hepatotoxicity section ends one paragraph
  with a dangling "Likelihood score:" and the next paragraph reads
  "Likelihood score: C (...)", giving the reference sentence
  "Likelihood score: Likelihood score: C (...)") and ending at the first
  ``.`` after the description's closing ``)``; if the ``)`` is missing
  (Flucytosine, Vemurafenib) it ends at the next ``.``; if the section
  text ends without a ``.`` (Fosamprenavir) a ``.`` is appended.  The
  search runs over the whole section's paragraph texts concatenated with
  a single space (this is what lets the Ramipril sentence span two
  paragraphs).  Paragraph text is built by joining ``itertext()`` parts
  with a space (so Diflunisal's ``<related-object>Likelihood score</related-object>: C``
  yields ``Likelihood score : C (...)``).
* The letter must be a standalone token after the last ``:`` before the
  parenthesised description; ``[H]`` / ``[HD]`` suffixes mean "high dose"
  (the base letter is the score; an extra ``:`` after the suffix, e.g.
  Trisalicylate ``A[HD]:``, is allowed); the letter may also be followed
  directly by ``)`` or ``.`` with no description (Trace Elements ``E).``).
* ``D*`` collapses to ``D``; ``E*`` is a real, distinct score and is kept.
* If the first Hepatotoxicity section contains likelihood sentences with two
  or more *distinct* letters (e.g. one per agent in a multi-agent chapter),
  or no letter at all (e.g. ``Likelihood score: cannot be assessed.``), the
  chapter is ambiguous: ``score`` and ``sentence`` are both ``null``.
  This covers Beta-2 Adrenergic Agonists, SGLT2 Inhibitors, Triptans,
  Vitamin B, Areca Nut, Jin Bu Huan and similar multi-agent chapters.
* When several sentences agree on one letter, the FIRST sentence is kept.
* The Hepatotoxicity section may be titled ``Hepatotoxicity`` or
  ``Hepatotoxicity, ...`` / ``Hepatotoxicity and ...`` (combined sections
  such as ``Hepatotoxicity, Mechanism of Injury``) — the first such section
  in document order is used, and only it (cf. SERMS: Raloxifene's ``C``;
  Mistletoe: the first agent's ``E``).  Five chapters have NO
  Hepatotoxicity section at all (Macular Degeneration Agents, Nimodipine,
  Prostacyclin Analogs, Selective Androgen Receptor Modulators, Trace
  Elements and Metals); for those the score is taken from the first
  ``OVERVIEW`` section instead, which holds the likelihood sentence(s).

NBK mapping
------------
The chapter XML files contain no NBK id. Titles are resolved to NBK ids via
NCBI E-utilities (``LiverTox[Book]`` esearch + batched esummary; the
``RID`` field is the NBK id), cached in ``<data-dir>/nbk_map.json``.
``title`` is the Bookshelf title, ``xml_title`` the ``.nxml`` title; they
differ for 8 chapters (e.g. ``Amisulpride`` vs ``Amisulpride: Short
Chapter``), which are matched by "live title starts with xml title + ': '".

Inputs
------
- ``--book-dir``: extracted book directory (default: ``./data/livertox_NBK547852``,
  falling back to ``/tmp/livertox_book/livertox_NBK547852``).
- ``--data-dir``: directory holding/creating the ``nbk_map.json`` cache.
- ``--nbk-map``: optional pre-built JSON mapping title -> NBK id.

Outputs
-------
- JSON dict ``NBK -> {"title", "xml_title", "score", "sentence"}``.

Usage
-----
    python3 02_extract_scores.py [--book-dir DIR] [--data-dir DIR] [--out FILE]

Verification status
-------------------
VERIFIED 2026-12-04 against ``livertox_scores2.json``: 0 diffs over all
1,378 chapters (score, sentence, title and xml_title all identical).
Distribution: A 108, B 115, C 152, D 173, E 426, E* 198, None 206
(1,172 with a score). Spot-checks: Atorvastatin=A, Metformin=B,
Ibuprofen=A, Amoxicillin=B, Chaparral=B.
NOTE on the task brief's numbers: the brief quotes "X 208" for ambiguous
chapters, but the reference JSON stores those as score ``null`` (no ``X``
value occurs in it); this script reproduces the reference (``null``).
The brief's distribution (A 109, B 119, C 153, D 176, E 424, E* 199)
also differs slightly from the reference; the reference counts above
are the verified ones.
"""

import argparse
import collections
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

# "likelihood score" followed by ":" or "," (singular "score" only).
ACCEPT_RE = re.compile(r"likelihood score\s*[:,]", re.IGNORECASE)
# The score letter: either the first token after the acceptance match, or
# right after a ":".  It must be followed (after an optional "*", an optional
# "[H]"/"[HD]" suffix and an optional ":") by "(", ")" or "." — this keeps a
# drug name's initial (e.g. "Drug A: E") from being mistaken for the letter.
LETTER_RE = re.compile(
    r"(?:^\s*|:\s*)([A-E])(\*?)\s*(?:\[[^\]]*\])?\s*:?\s*(?=[(\).]|$)")
# A sentence boundary (". " + capital / "(") before the letter means the
# acceptance match belonged to a different, letter-less sentence.
BOUNDARY_RE = re.compile(r"\.\s+[A-Z(]")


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


def score_section_paras(book_part):
    """Paragraph texts of the section the score is taken from: the first
    section titled 'Hepatotoxicity' (any depth; also combined titles
    'Hepatotoxicity, ...' / 'Hepatotoxicity and ...'), falling back to the
    first 'OVERVIEW' section for the few chapters with no Hepatotoxicity
    section.  Each paragraph's text is built by joining its itertext()
    parts with a space (see the header: this is how the reference sentence
    for Diflunisal gets 'Likelihood score : C')."""
    hep_titles = ("Hepatotoxicity",)
    for sec in book_part.iter("sec"):
        title = (sec.findtext("title") or "").strip()
        if (title == "Hepatotoxicity" or title.startswith("Hepatotoxicity,")
                or title.startswith("Hepatotoxicity and")):
            return [re.sub(r"\s+", " ", " ".join(p.itertext())).strip()
                    for p in sec.iter("p")]
    for sec in book_part.iter("sec"):
        title = (sec.findtext("title") or "").strip()
        if title == "OVERVIEW" or title.startswith("OVERVIEW"):
            return [re.sub(r"\s+", " ", " ".join(p.itertext())).strip()
                    for p in sec.iter("p")]
    return []


def sentence_end(text, pos):
    """Index just past the first '.' at or after ``pos``; len(text) if none."""
    dot = text.find(".", pos)
    return dot + 1 if dot != -1 else len(text)


LH_RE = re.compile(r"likelihood score", re.IGNORECASE)
SENT_BOUNDARY_RE = re.compile(r"\.\s+(?=[A-Z(])")


def sentence_start(text, m_start):
    """Start of the sentence containing the match: the first 'likelihood
    score' occurrence at/after the previous sentence boundary ('.' + space
    + capital/'(') and at/before the match — this is what reproduces
    Ramipril's doubled 'Likelihood score: Likelihood score: C ...'."""
    # (Slicing rather than finditer(..., endpos=m_start): the boundary '.'
    # often sits immediately before the match, and a lookahead peeking at
    # the match's first character would fail at an endpos cut.)
    bounds = [bm.end() for bm in SENT_BOUNDARY_RE.finditer(text[:m_start + 1])]
    b = bounds[-1] if bounds else 0
    for lh in LH_RE.finditer(text, b, m_start + 1):
        return lh.start()
    return m_start


def extract_score(paras):
    """Return (score, sentence) or (None, None) from a section's paragraphs.

    The paragraphs are concatenated into one text (single spaces) before
    searching, so a likelihood sentence split across two paragraphs
    (Ramipril) is still found whole.
    """
    text = re.sub(r"\s+", " ", " ".join(paras)).strip()
    sentences = []
    for m in ACCEPT_RE.finditer(text):
        after = text[m.end():m.end() + 200]
        lm = LETTER_RE.search(after)
        if not lm:
            continue
        # The letter must not be separated from the match by a sentence end.
        if BOUNDARY_RE.search(after[:lm.start()]):
            continue
        letter, star = lm.group(1), lm.group(2)
        score = "E*" if (letter == "E" and star) else letter  # D* -> D
        # Sentence end: first '.' after the description's closing ')'
        # (or after the letter if there is no '(').
        abs_lm_end = m.end() + lm.end()
        rest = text[abs_lm_end:]
        if rest.startswith("("):
            close = text.find(")", abs_lm_end)
            if close != -1:
                end = sentence_end(text, close + 1)
            else:
                end = sentence_end(text, abs_lm_end)
        else:
            end = sentence_end(text, abs_lm_end)
        sentence = text[sentence_start(text, m.start()):end].strip()
        if not sentence.endswith("."):
            sentence += "."
        sentences.append((score, sentence))
    if not sentences:
        return None, None
    letters = {s for s, _ in sentences}
    if len(letters) != 1:
        return None, None
    return sentences[0]


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Extract LiverTox likelihood scores from chapter XML.")
    ap.add_argument("--book-dir", default=None,
                    help="Extracted book dir (default: ./data/livertox_NBK547852, "
                         "else /tmp/livertox_book/livertox_NBK547852).")
    ap.add_argument("--data-dir", default="./data",
                    help="Dir for the nbk_map.json cache (default ./data).")
    ap.add_argument("--nbk-map", default=None,
                    help="Optional pre-built title->NBK JSON.")
    ap.add_argument("--out", default="./data/livertox_scores.json",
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
        paras = score_section_paras(book_part)
        score, sentence = extract_score(paras)
        out[nbk] = {"title": live_title, "xml_title": xml_title,
                    "score": score, "sentence": sentence}

    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True, ensure_ascii=False)

    dist = collections.Counter(v["score"] for v in out.values())
    n_scored = sum(1 for v in out.values() if v["score"] is not None)
    print(f"Parsed {n_files} .nxml files; mapped {len(out)} chapters.")
    print(f"Chapters with a score: {n_scored}; without: {len(out) - n_scored}.")
    print("Distribution:", dict(sorted(dist.items(), key=lambda kv: str(kv[0]))))
    print(f"Wrote {args.out} ({len(out)} chapters).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
