#!/usr/bin/env python3
"""07_extract_preview.py — Pre-fill pattern / latency / preview sentence per chapter.

What it does
------------
From each chapter's HTML (the output of 03_extract_content.py, i.e. the
``livertox_content5.json`` format), derive a short "pattern of injury"
label, a short "typical latency" phrase, and a 1-2 sentence preview,
for the checker's pre-filled card fields.

Rules (reverse-engineered from the reference data; this is a clean
re-implementation of the original ``extract_preview.py``)
--------------------------------------------------------
* Search NARRATIVE sections ONLY, in this order: Hepatotoxicity,
  OVERVIEW, Background, Outcome and Management, Mechanism of Injury.
  References/bibliography and case reports are NEVER used (they describe
  single papers/cases, not the typical pattern/latency).  A section is
  the text between its ``<h4>`` heading and the next ``<h4>``; a section
  that is last in the chapter (no following ``<h4>``) yields no text.
* Sentences are split on ``(?<=[.!?])\\s+``; sentences starting with
  "(" are skipped.
* Pattern label: the first sentence (in section order) that yields a
  label AND contains a context word (``pattern|enzyme|injury|hepatitis``).
  The label is built from the words hepatocellular / cholestatic / mixed
  present in the sentence; sentences mentioning carcinoma/cancer are
  skipped.  Labels: "Hepatocellular", "Cholestatic", "Mixed",
  "Hepatocellular or cholestatic", "Hepatocellular (sometimes mixed)",
  "Cholestatic (sometimes mixed)", "Hepatocellular, cholestatic or mixed".
* Latency phrase: the first sentence matching a latency context
  (``latency|time to onset|onset (is|was|usually|typically)|within N|after N``)
  from which a time phrase can be extracted.  A time range
  ``N to/and/-/en-dash M unit`` -> "N\\u2013M unit" (en dash, e.g.
  "1\\u20133 months", "1\\u20138 weeks"); else "Within N unit" or
  "After N unit" (unit normalised to plural: days/weeks/months/years).
* No-injury: if the Hepatotoxicity text matches a no-injury pattern
  (e.g. "no reports of", "has not been associated with",
  "yet to be published reports", "no instances of clinically apparent
  liver injury") AND no pattern/latency was found, the chapter gets
  pattern "No liver injury reported", latency "Not applicable",
  preview "".
* One-sided results get the other field = "Not stated".
* Preview: the latency sentence + the pattern sentence (in that order),
  deduplicated, joined with a space.  Chapters with neither pattern nor
  latency (and no no-injury match) get NO entry at all.
* A chapter is processed only while pattern or latency is still missing;
  the loop breaks early once both are found.

Inputs
------
- ``--content``: chapter-HTML JSON (NBK -> HTML string).  Default:
  ``livertox_content5.json`` in the data dir if present, else
  ``./data/livertox_content.json`` (the output of 03_extract_content.py).

Outputs
-------
- JSON dict ``NBK -> {"pattern", "latency", "preview"}`` (``--out``).

Usage
-----
    python3 07_extract_preview.py [--content FILE] [--out FILE]

Verification status
-------------------
VERIFIED 2026-12-04 against ``livertox_preview.json``: 875/875 entries
byte-identical (0 diffs).  Pattern 524, latency 460, both 344, preview
sentences 640, no-injury 235.  Spot-checks: Abacavir NBK548225
"Hepatocellular or cholestatic" / "1\\u20133 months"; ACE Inhibitors
NBK548912 "Cholestatic" / "1\\u20138 weeks"; Acamprosate NBK548677
no-injury values.
"""

import argparse
import json
import os
import re
import sys

# Narrative sections only, in search order.  References/bibliography and
# case reports are never searched (they caused false positives).
SECTIONS = ["Hepatotoxicity", "OVERVIEW", "Background",
            "Outcome and Management", "Mechanism of Injury"]

NO_INJ = re.compile(
    r"no (?:instances?|published (?:reports?|instances?)) of "
    r"(?:clinically apparent )?(?:liver injury|hepatotoxicity)"
    r"|no convincing (?:published )?instances? of (?:clinically apparent )?"
    r"liver injury"
    r"|has not been (?:linked|associated) (?:to|with) (?:episodes? of )?"
    r"(?:liver enzyme elevations|clinically apparent liver injury|liver injury|"
    r"hepatotoxicity)"
    r"|there have (?:yet to be|been no) (?:published )?reports? of "
    r"(?:clinically apparent )?(?:liver injury|hepatotoxicity|acute liver injury)"
    r"|no (?:published )?reports? of (?:clinically apparent )?"
    r"(?:liver injury|hepatotoxicity)"
    r"|have not been (?:reported|published)"
    r"|has not been associated with (?:serum enzyme elevations|liver injury)"
    r"|not been associated with (?:clinically apparent )?"
    r"(?:liver injury|hepatotoxicity)",
    re.I)

TIME_RANGE = re.compile(
    r"(\d+)\s*(?:to|\u2013|-|and)\s*(\d+)\s*(days?|weeks?|months?|years?)",
    re.I)
TIME_WITHIN = re.compile(
    r"within\s+(?:about\s+)?(\d+)\s*(days?|weeks?|months?|years?)", re.I)
TIME_AFTER = re.compile(
    r"(?:after|following)\s+(?:about\s+)?(\d+)\s*(days?|weeks?|months?|years?)",
    re.I)

PAT_CTX = re.compile(r"pattern|enzyme|injury|hepatitis", re.I)
LAT_CTX = re.compile(
    r"latency|time to onset|onset (?:is|was|usually|typically)|within \d|after \d",
    re.I)


def strip_tags(html):
    """Remove tags (replaced by a space) and collapse whitespace."""
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


def section_text(html, name):
    """Plain text of one <h4> section (up to the next <h4>), or ''.

    A section that is last in the chapter (no following <h4>) yields ''
    — this is the original behaviour and matches the reference.
    """
    m = re.search(r"<h4>" + re.escape(name) + r"</h4>(.*?)<h4>", html, re.S)
    return strip_tags(m.group(1)) if m else ""


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def pattern_label(sentence):
    """Short pattern label from one sentence, or None."""
    s = sentence.lower()
    if "carcinoma" in s or "cancer" in s:
        return None
    has_h = "hepatocellular" in s
    has_c = "cholestatic" in s
    has_m = bool(re.search(r"\bmixed\b", s))
    if has_h and has_c and has_m:
        return "Hepatocellular, cholestatic or mixed"
    if has_h and has_c:
        return "Hepatocellular or cholestatic"
    if has_h and has_m:
        return "Hepatocellular (sometimes mixed)"
    if has_c and has_m:
        return "Cholestatic (sometimes mixed)"
    if has_h:
        return "Hepatocellular"
    if has_c:
        return "Cholestatic"
    if has_m:
        return "Mixed"
    return None


def _unit(unit):
    unit = unit.lower()
    return {"day": "days", "week": "weeks", "month": "months",
            "year": "years"}.get(unit.rstrip("s"), unit)


def latency_phrase(sentence):
    """Short latency phrase from one sentence, or None."""
    m = TIME_RANGE.search(sentence)
    if m:
        return "%s\u2013%s %s" % (m.group(1), m.group(2), _unit(m.group(3)))
    m = TIME_WITHIN.search(sentence)
    if m:
        return "Within %s %s" % (m.group(1), _unit(m.group(2)))
    m = TIME_AFTER.search(sentence)
    if m:
        return "After %s %s" % (m.group(1), _unit(m.group(2)))
    return None


def extract_preview(html):
    """Return {"pattern", "latency", "preview"} for one chapter, or None."""
    texts = [section_text(html, name) for name in SECTIONS]
    pattern = None
    pattern_sent = None
    latency = None
    latency_sent = None
    for text in texts:
        if not text:
            continue
        for sent in sentences(text):
            if sent.startswith("("):
                continue
            if pattern is None:
                label = pattern_label(sent)
                if label and PAT_CTX.search(sent):
                    pattern = label
                    pattern_sent = sent
            if latency is None and LAT_CTX.search(sent):
                phrase = latency_phrase(sent)
                if phrase:
                    latency = phrase
                    latency_sent = sent
        if pattern and latency:
            break
    hepatotoxicity = texts[0]
    no_injury = bool(NO_INJ.search(hepatotoxicity)) if hepatotoxicity else False
    if no_injury and not pattern and not latency:
        return {"pattern": "No liver injury reported",
                "latency": "Not applicable", "preview": ""}
    if pattern or latency:
        # Preview: the latency sentence + the pattern sentence, in that
        # order, deduplicated.
        preview = []
        for sent in (latency_sent, pattern_sent):
            if sent and sent not in preview:
                preview.append(sent)
        return {"pattern": pattern or "Not stated",
                "latency": latency or "Not stated",
                "preview": " ".join(preview)}
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Pre-fill pattern / latency / preview sentence per "
                    "LiverTox chapter from its HTML.")
    ap.add_argument("--content", default=None,
                    help="Chapter-HTML JSON (NBK -> HTML). Default: "
                         "livertox_content5.json in the data dir if present, "
                         "else ./data/livertox_content.json.")
    ap.add_argument("--data-dir", default="./data",
                    help="Dir holding the reference content JSON (default ./data).")
    ap.add_argument("--out", default="./data/livertox_preview.json",
                    help="Output JSON path (default ./data/livertox_preview.json).")
    args = ap.parse_args(argv)

    content_path = args.content
    if content_path is None:
        for cand in (os.path.join(args.data_dir, "livertox_content5.json"),
                     "./data/livertox_content.json"):
            if os.path.exists(cand):
                content_path = cand
                break
    if not content_path or not os.path.exists(content_path):
        print(f"ERROR: chapter HTML JSON not found: {content_path or '(none)'}.\n"
              "Run 03_extract_content.py first, or pass --content.",
              file=sys.stderr)
        return 2

    with open(content_path) as fh:
        content = json.load(fh)

    out = {}
    stats = {"pattern": 0, "latency": 0, "both": 0, "noinj": 0,
             "preview": 0, "none": 0}
    for nbk, html in content.items():
        entry = extract_preview(html)
        if entry is None:
            stats["none"] += 1
            continue
        out[nbk] = entry
        if entry["pattern"] == "No liver injury reported":
            stats["noinj"] += 1
        else:
            if entry["pattern"] != "Not stated":
                stats["pattern"] += 1
            if entry["latency"] != "Not stated":
                stats["latency"] += 1
            if (entry["pattern"] != "Not stated"
                    and entry["latency"] != "Not stated"):
                stats["both"] += 1
            if entry["preview"]:
                stats["preview"] += 1

    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(out, fh, ensure_ascii=False)

    print(f"Chapters with content: {len(content)}; preview entries: {len(out)}.")
    print(f"Pattern: {stats['pattern']}; latency: {stats['latency']}; "
          f"both: {stats['both']}; no-injury: {stats['noinj']}; "
          f"preview sentences: {stats['preview']}; "
          f"no entry: {stats['none']}.")
    print(f"Wrote {args.out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
