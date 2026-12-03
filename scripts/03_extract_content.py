#!/usr/bin/env python3
"""03_extract_content.py — Extract full chapter text as HTML from LiverTox .nxml.

What it does
------------
Parses every chapter ``.nxml`` file of the extracted LiverTox book (LitArch
snapshot, NBK547852) and renders each chapter as a single HTML string
(sections as ``<h4>`` headings, paragraphs, tables, figures, references).

Rendering model (reverse-engineered from the reference data)
--------------------------------------------------------------
The extractor is REGEX-based on the raw XML text for inline content (the
original v5 extractor worked that way), with an ElementTree walk for the
section structure.

Inline text (``clean_text``): ``<xref>`` keeps its text; ``<ext-link>``
keeps its text unless it is exactly "COMPLETE LABELING", "PubMed
Citation" or "Contact Us", or its text starts with "http", or its href
ends in ".pdf" (those are dropped); ``<related-object>`` and
``<disp-formula>`` are stripped (text and all); ``<bold>`` -> ``<b>``,
``<sup>``/``<sub>`` kept, ``<italic>`` without attributes -> ``<i>``.
Crucially, ``<italic toggle="yes">`` (ALL italics in the book carry
that attribute) does NOT match the no-attribute tag regex, so it is
replaced by a single space while its closing ``</italic>`` becomes
``</i>`` — hence the reference's characteristic " text</i>" italics
with a leading space and no opening ``<i>``.  All other tags become a
single space; whitespace is then collapsed, the text unescaped and
re-escaped (so ``&quot;``/``&#x27;``/``&amp;`` survive), and URLs are
removed.  The result has no double spaces.

Sections: top-level ``<sec>`` children of ``<body>`` are rendered when
their title is in KEEP (see below); a section renders as
``<h4>{title}</h4>`` followed by its direct block content (paragraphs,
tables, figures, ref-lists) plus the content of its FIRST nested
``<sec>`` child (rendered WITHOUT a heading, recursively), while its
SUBSEQUENT nested ``<sec>`` children render as their own ``<h4>``
sections (if kept).  This is why an OVERVIEW's Introduction renders as
plain paragraphs under OVERVIEW, while its Background / Hepatotoxicity /
Mechanism / Outcome render as separate ``<h4>`` sections, and why a
"Representative Cases" section's Case 1 renders without a heading while
its Laboratory Values / Comment and Case 2+ render as ``<h4>``s.

Special cases:
* "CASE REPORTS" renders ONLY the first nested Case section's direct
  paragraphs plus its first nested sub-section's table (Key Points) —
  its Laboratory Values / Comment and Case 2+ are dropped entirely
  (drug chapters never show them as headings, unlike phenotype
  chapters' "Representative Cases").
* Titles in DROP_SUBTREE (all-caps variant spellings such as
  "CASE REPORT", "CHEMICAL FORMULAS AND STRUCTURES", "CITED REFERENCE",
  and near-duplicate section titles such as "Mechanism of Liver Injury")
  are skipped with their whole subtree.
* Other non-kept, title-case sections (agent wrappers such as
  "American Mistletoe", "Bazedoxifene", "Raloxifene", the
  "Beta Adrenergic Agonists Used for Asthma: ..." wrapper in the
  Beta-2 Adrenergic Agonists chapter, and the
  "OVERVIEW Oprelvekin [Interleukin-11]" heading) render no heading
  and no direct content, but their nested sections are still recursed
  into (so their Background / Hepatotoxicity / ... render) — with the
  FIRST nested section dropped.  The Beta-2 wrapper is a wrapper, not
  a DROP_SUBTREE entry: its Hepatotoxicity and Outcome and Management
  render as ``<h4>``s.
* ``<p content-type="pubmed-excerpt">`` paragraphs are dropped entirely
  (313 total: 303 in OVERVIEW, 6 in ANNOTATED BIBLIOGRAPHY, 1 in an
  empty-title section).
* A top-level "Histologic Images" section renders only when the
  preceding top-level section rendered (Acute Hepatitis follows the
  dropped all-caps "HEPATIC HISTOLOGY OF ACUTE HEPATITIS" and drops
  it; the other four chapters with the section follow a rendered
  "Hepatic Histology ..." / "Representative Cases" and keep it).
  The mechanism in the original extractor is not known; this rule
  reproduces the reference exactly.
* "Hepatic Histology" headings match both "of ..." and "in ..."
  forms (``^Hepatic Histology (of|in)\b``).
* ``<list>`` elements render as nothing (the reference has no ``<ul>``).
  ``<boxed-text>`` children render (PRODUCT INFORMATION in SERMS);
  ``<disp-quote>`` children render (bare-body chapters).
* Tables: ``<table-wrap>`` -> ``<table>`` with thead/tbody/tfoot;
  every th/td keeps the source ``rowspan``/``colspan`` (the book's
  tables carry ``rowspan="1" colspan="1"``); a cell whose rendered text
  is empty and which contains a ``<graphic>`` renders as
  "[structure diagram]"; a ``<caption>`` renders as a bare
  ``<caption>`` element before the table; a ``<table-wrap-foot>``
  renders as ``<p class="tfn">``.
* Figures: each ``<fig>`` renders as one
  ``<p class="figcap"><b>Figure.</b> {caption + long-desc}</p>``
  (label "Figure." is hardcoded; the caption text is used verbatim).
* CITED REFERENCES: each ref -> ``<p class="ref"><span class="ref-n">
  {label}.</span> {citation}</p>`` (label from ``<label>`` else
  sequential); ``<pub-id pub-id-type="pmid">`` -> "PMID: NNNN";
  doi pub-ids render as "doi: NNNN".
* ANNOTATED BIBLIOGRAPHY: each ref renders TWICE — first all
  annotation-only paragraphs (``<p>{annotation}</p>``), then all ref
  paragraphs (``<p class="ref">... {citation} <i>{annotation}</i></p>``,
  which ends in the characteristic ``</i></i>`` because the annotation
  text itself ends in a stray ``</i>``).  Refs without an annotation
  render a single ref paragraph.
* OTHER REFERENCE LINKS: direct ``<p>`` children render; ``<list>``
  children render nothing (so some chapters have the heading only).
* Section-less topic chapters (8: Antithyroid Agents NBK548603,
  Clinical Outcomes NBK548116, Categorization Of The Likelihood...
  NBK548392, Immunological Features NBK548549, Liver Biopsy NBK548648,
  Phenotypes... NBK548473, Severity Grading... NBK548241, Causality
  Assessment Tools NBK548543) have bare ``<p>``/``<list>``/``<table>``
  in ``<body>`` with no ``<sec>`` wrappers — render them under an
  "Overview" heading (bare-body fallback).  Chapters that HAVE named
  sections drop their bare top-level content.
* The 15 unmapped .nxml files are front matter (TOC, Disclaimer,
  glossary, etc.) and are excluded.  Marstacimab (NBK626170) has no
  .nxml in this snapshot and is absent from the output.

Section headings are rendered from the RAW title text (regex on the
file text, entities intact, then HTML-escaped), because the reference
double-escapes character references in titles (e.g.
``Maria &amp;#x00026; Victorino (M &amp;#x00026; V) Scale``).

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
- JSON dict ``NBK -> chapter HTML string`` (``--out``).

Usage
-----
    python3 03_extract_content.py [--book-dir DIR] [--data-dir DIR]
        [--out FILE]

Verification status
-------------------
VERIFIED 2026-12-04 against ``livertox_content5.json``: 1,378/1,378
chapters byte-identical (0 diffs).  1,334 tables, 35,964 cited refs,
22 figcaps, 35.27 MB total HTML.  Known-good check: Atorvastatin's
rendered plain text (remove tags with ``re.sub(r'<[^>]+>', '', ...)``,
``html.unescape``, collapse whitespace, excluding OTHER REFERENCE
LINKS) is 132,140 chars.
"""

import argparse
import glob
import html as htmllib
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

# ---------------------------------------------------------------------------
# Section titles
# ---------------------------------------------------------------------------

# Titles rendered as <h4> sections (exact match, after stripping).
KEEP_TITLES = {
    "OVERVIEW", "Background", "Hepatotoxicity", "Mechanism of Injury",
    "Outcome and Management", "CASE REPORTS", "PRODUCT INFORMATION",
    "CHEMICAL FORMULA AND STRUCTURE", "CITED REFERENCES",
    "ANNOTATED BIBLIOGRAPHY", "OTHER REFERENCE LINKS",
    "Laboratory Values", "Comment", "Representative Cases",
    "Key Points", "Histologic Images", "Hepatic Histology",
    "Manual of Operations",
    "RUCAM Scale", "Naranjo Scale", "Bayesian Assessment",
    "Causality Assessment by Expert Opinion",
    "Causality Assessment in the Drug-Induced Liver Injury Network",
    "Comparison of Probability Scales", "Time to Onset",
    "Time to Recovery", "Clinical Pattern", "Injury Pattern",
    "Clinical Phenotype", "Exclusion of Other Diagnoses",
    "Known Cause of Liver Injury", "Response to Reexposure",
    "Complexities in Making Diagnosis",
    "M & V Causality Assessment Scale",
    "Naranjo Algorithm - ADR Probability Scale",
    "Instructions for Using the ADR Probability Scale",
    "Maria & Victorino (M & V) Scale",
    "Histology of Drug Induced Chronic Hepatitis",
}

# Title patterns rendered as <h4> sections (matched on the stripped title).
KEEP_PATTERNS = [
    re.compile(r"^Case [2-9]\b"),            # Case 2+ (never Case 1)
    re.compile(r"^Hepatic Histology (of|in)\b"),  # "of ..." and "in ..." forms
    re.compile(r"^Histology of\b"),
]

# Titles skipped with their whole subtree.
DROP_SUBTREE_TITLES = {
    "CASE REPORT", "CHEMICAL FORMULAS AND STRUCTURES",
    "CITED REFERENCE", "CITED REFRENCES", "BIBLIOGRAPHY",
    "REFERENCES", "Selected References", "SELECTED BIBLIOGRAPHY",
    "OHTER REFERENCE LINKS", "REPRESENTATIVE CASES",
    "CASE REPORTS SUBMITTED TO LIVERTOX", "NOTE",
    "SELECTED ANNOTATED BIBLIOGRAPHY", "ANNOTATED SELECTED BIBLIOGRAPHY",
    "SELECTED REFERENCES",
    "Mechanism of Liver Injury", "Mechanism of Hepatotoxicity",
    "Mechanism of liver injury", "Mechanism of injury",
    "Management", "Management and Outcome",
    "Hepatotoxicity, Outcome and Management",
    "Hepatotoxicity, Mechanism of Injury",
    "Drugs Associated with Vanishing Bile Duct Syndrome",
    "Histopathology", "* Standard values",
    "Drugs for Hepatitis B", "Drugs for Influenza",
    "Drugs for COVID-19", "Drugs for Orthopox Viruses (Smallpox, Mpox)",
    "Reye Syndrome", "CHOLESTATIC HEPATITIS (EXAMPLE 2)",
    "BNT162b2, Tozinameran (Pfizer, BioNTech)",
    "mRNA-1273 (Moderna)",
    "ChAdOx1 nCoV-19, AZD1222 (Oxford, AstraZeneca)",
    "Ad26.COV2.S, JNJ-78436735 (Janssen, Johnson & Johnson)",
    "NVX-CoV2373 (Novavax)",
    "Gam-COVID-Vac, Sputnik-V (Gamaleya National Center, Russia)",
    "Sinopharm COVID-19 Vaccine (Sinopharm, Beijing) and Corona Vac (Sinovac)",
}

DROP_LINK_TEXT = ("PubMed Citation", "COMPLETE LABELING", "Contact Us")

# ---------------------------------------------------------------------------
# NBK mapping (E-utilities, cached)
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Inline text
# ---------------------------------------------------------------------------


def esc(s):
    return htmllib.escape(s, quote=False)


def clean_text(x):
    """JATS inline XML -> plain escaped text with <sup>/<sub>/<i>/<b> kept.

    Tags other than the listed inline tags become a single space; in
    particular ``<italic toggle="yes">`` (every italic in the book)
    becomes a space while ``</italic>`` becomes ``</i>``.
    """
    x = re.sub(r"<xref[^>]*>(.*?)</xref>", r"\1", x, flags=re.S)

    def ext_repl(m):
        inner = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        if "http" in inner or inner in DROP_LINK_TEXT:
            return ""
        return m.group(1)

    x = re.sub(r"<ext-link[^>]*>(.*?)</ext-link>", ext_repl, x, flags=re.S)
    x = re.sub(r"<(sup|sub|i|b|em|strong|bold|italic)>",
               lambda m: "@@" + {"bold": "b", "italic": "i"}.get(m.group(1), m.group(1)) + "@@",
               x)
    x = re.sub(r"</(sup|sub|i|b|em|strong|bold|italic)>",
               lambda m: "@@/" + {"bold": "b", "italic": "i"}.get(m.group(1), m.group(1)) + "@@",
               x)
    x = re.sub(r"<[^>]+>", " ", x)
    x = htmllib.unescape(x)
    x = re.sub(r"https?://\S+", "", x)
    x = re.sub(r"\bwww\.\S+", "", x)
    x = re.sub(r"\s+", " ", x).strip()
    x = htmllib.escape(x)
    for tag in ("sup", "sub", "i", "b", "em", "strong"):
        x = x.replace(f"@@{tag}@@", f"<{tag}>").replace(f"@@/{tag}@@", f"</{tag}>")
    return x


def tidy_citation(x):
    x = re.sub(r"\s+([,.;:)\]])", r"\1", x)
    x = re.sub(r"([(])\s+", r"\1", x)
    x = re.sub(r"\s+-\s+", "-", x)
    x = re.sub(r"\s+", " ", x).strip()
    return x


# ---------------------------------------------------------------------------
# Tables, figures, references
# ---------------------------------------------------------------------------


def convert_table(tw):
    """JATS table-wrap XML -> HTML table (+ optional caption / foot)."""
    out = []
    cap = re.search(r"<caption>(.*?)</caption>", tw, re.S)
    if cap:
        ct = clean_text(cap.group(1))
        if ct:
            out.append(f"<caption>{ct}</caption>")
    tm = re.search(r"<table[^>]*>(.*?)</table>", tw, re.S)
    if not tm:
        return ""
    tbl = tm.group(1)
    tbl = re.sub(r"<colgroup>.*?</colgroup>", "", tbl, flags=re.S)
    tbl = re.sub(r"<col[^>]*/?>", "", tbl)
    rows = []
    for part in ("thead", "tbody", "tfoot"):
        pm = re.search(r"<" + part + r"[^>]*>(.*?)</" + part + r">", tbl, re.S)
        if not pm:
            continue
        rhtml = []
        for rm in re.finditer(r"<tr[^>]*>(.*?)</tr>", pm.group(1), re.S):
            cells = []
            for cm in re.finditer(r"<(th|td)((?:\s[^>]*)?)>(.*?)</\1>", rm.group(1), re.S):
                tag, attrs, inner = cm.group(1), cm.group(2), cm.group(3)
                has_graphic = ("<graphic" in inner or 'object-type="image"' in inner
                               or "ext-image-back-link" in inner)
                inner = inner.replace("<break/>", "<br>").replace("<break />", "<br>")
                keep = ""
                for a in ("rowspan", "colspan"):
                    am = re.search(a + r'="(\d+)"', attrs)
                    if am:
                        keep += f' {a}="{am.group(1)}"'
                ctxt = clean_text(inner)
                if not ctxt and has_graphic:
                    ctxt = "[structure diagram]"
                cells.append(f"<{tag}{keep}>{ctxt}</{tag}>")
            if cells:
                rhtml.append("<tr>" + "".join(cells) + "</tr>")
        if rhtml:
            rows.append(f"<{part}>" + "".join(rhtml) + f"</{part}>")
    if not rows:
        return ""
    out.append("<table>" + "".join(rows) + "</table>")
    foot = re.search(r"<table-wrap-foot>(.*?)</table-wrap-foot>", tw, re.S)
    if foot:
        ft = clean_text(foot.group(1))
        if ft:
            out.append(f'<p class="tfn">{ft}</p>')
    return "".join(out)


def convert_ref_list(xml):
    """JATS ref-list XML -> ref paragraphs (annotations inline only).

    Each ref -> ``<p class="ref"><span class="ref-n">{label}.</span>
    {citation} <i>{annotation}</i></p>``.  The annotation-only
    paragraphs are NOT rendered here: they are produced by the ``<p>``
    pass in ``render_blocks`` (which finds the ``<p>`` elements inside
    ``<annotation>``), so they appear before the ref paragraphs.
    """
    out = []
    for i, m in enumerate(re.finditer(r"<ref[^>]*>(.*?)</ref>", xml, re.S), 1):
        inner = m.group(1)
        label_m = re.search(r"<label>(.*?)</label>", inner, re.S)
        label = clean_text(label_m.group(1)) if label_m else str(i)
        ann = ""
        am = re.search(r"<annotation>(.*?)</annotation>", inner, re.S)
        if am:
            at = clean_text(am.group(1))
            if at:
                ann = " <i>" + at + "</i>"
            inner = inner.replace(am.group(0), "")
        inner = re.sub(r'<pub-id[^>]*pub-id-type="pmid"[^>]*>(.*?)</pub-id>',
                       r"PMID: \1", inner)
        inner = re.sub(r'<pub-id[^>]*pub-id-type="doi"[^>]*>(.*?)</pub-id>',
                       r"doi: \1", inner)
        cm = re.search(r"<mixed-citation[^>]*>(.*?)</mixed-citation>", inner, re.S)
        cit = tidy_citation(clean_text(cm.group(1))) if cm else tidy_citation(clean_text(inner))
        if not cit:
            continue
        out.append(f'<p class="ref"><span class="ref-n">{label}.</span> {cit}{ann}</p>')
    return "".join(out)


def convert_fig(xml):
    """JATS fig XML -> one <p class="figcap"> (caption + long-desc)."""
    cap = re.search(r"<caption>(.*?)</caption>", xml, re.S)
    cap_txt = ""
    if cap:
        cap_txt = " ".join(clean_text(x) for x in
                           re.findall(r"<p>(.*?)</p>", cap.group(1), re.S))
    ld = re.search(r"<long-desc>(.*?)</long-desc>", xml, re.S)
    ld_txt = clean_text(ld.group(1)) if ld else ""
    bits = [b for b in (cap_txt, ld_txt) if b and b not in cap_txt]
    if not bits:
        return ""
    return '<p class="figcap"><b>Figure.</b> ' + " ".join(bits) + "</p>"


# ---------------------------------------------------------------------------
# Section rendering (ElementTree walk + regex block rendering)
# ---------------------------------------------------------------------------

TAG_RE = re.compile(r"<[^>]+>")


def strip_related_objects_and_formulas(xml):
    xml = re.sub(r"<related-object[^>]*>.*?</related-object>", "", xml, flags=re.S)
    xml = re.sub(r"<disp-formula.*?</disp-formula>", "", xml, flags=re.S)
    xml = re.sub(r"<fn[^>]*>.*?</fn>", "", xml, flags=re.S)
    return xml


def render_blocks(el):
    """Render the direct block children of a <sec>/<body>/<boxed-text>.

    The children are serialised to one string and processed with regex,
    mirroring the original v5 extractor: tables and figures are pulled
    out first (as placeholders, to keep their position); then
    ``<related-object>``, ``<disp-formula>`` and ``<fn>`` are stripped
    from the WHOLE string — so a self-closing ``<related-object/>``
    swallows through to the next ``</related-object>`` even across
    ``<p>`` boundaries (merging the "Drug Class:" and "Other Drugs in
    the Subclass" paragraphs, as the reference does); then ``<list>``
    elements are removed entirely (their ``<list-item>`` paragraphs
    must not render); then bare ``<p>`` elements (the regex only matches
    ``<p>`` with no attributes, so ``<p content-type="pubmed-excerpt">``
    paragraphs are dropped) and figures are rendered in document order,
    followed by the ref-list.  Nested <sec> children are NOT rendered
    here (the section walker handles them).

    Returns a list of HTML strings in document order.
    """
    xml = "".join(ET.tostring(child, encoding="unicode") for child in el
                  if child.tag not in ("title", "sec"))
    if not xml:
        return []
    tables = re.findall(r"<table-wrap.*?</table-wrap>", xml, re.S)
    xml = re.sub(r"<table-wrap.*?</table-wrap>", "\n@@TABLE@@\n", xml, flags=re.S)
    figs = []

    def fig_repl(m):
        fh = convert_fig(m.group(0))
        if fh:
            figs.append(fh)
            return "\n@@FIG%d@@\n" % (len(figs) - 1)
        return ""

    xml = re.sub(r"<fig[^>]*>.*?</fig>", fig_repl, xml, flags=re.S)
    xml = strip_related_objects_and_formulas(xml)
    xml = re.sub(r"<list[^>]*>.*?</list>", "", xml, flags=re.S)
    out = []
    parts = xml.split("@@TABLE@@")
    ti = 0
    for pi, part in enumerate(parts):
        # NOTE: the <p> regex allows attributes (ElementTree's
        # serialisation adds an xmlns:ns0 declaration to a <p> that
        # contains an xlink:href, so a bare "<p>" would miss those
        # paragraphs) but requires a word boundary after "p" — a plain
        # "<p([^>]*)>" would also match "<pub-id ...>" tags.  <p
        # content-type="pubmed-excerpt"> is skipped explicitly.
        for m in re.finditer(r"<p(\s[^>]*)?>(.*?)</p>|@@FIG(\d+)@@", part, re.S):
            if m.group(3) is not None:
                out.append(figs[int(m.group(3))])
                continue
            if "pubmed-excerpt" in (m.group(1) or ""):
                continue
            txt = clean_text(m.group(2))
            if txt:
                out.append(f"<p>{txt}</p>")
        rl = convert_ref_list(part)
        if rl:
            out.append(rl)
        if pi < len(parts) - 1 and ti < len(tables):
            th = convert_table(tables[ti])
            ti += 1
            if th:
                out.append(th)
    return out


def section_title(sec):
    """Title text of a <sec>: the DIRECT text of its <title> element only.

    This mirrors the v5 extractor's regex ``<title>([^<]+)</title>``:
    a title whose text sits inside a child element (Kelp's
    ``<title><bold>OVERVIEW</bold></title>``) reads as EMPTY, and the
    whole section is dropped.  ``itertext()`` would wrongly recover it.
    """
    title_el = sec.find("title")
    if title_el is None:
        return ""
    return (title_el.text or "").strip()


def is_kept(title):
    if title in KEEP_TITLES:
        return True
    return any(pat.search(title) for pat in KEEP_PATTERNS)


def render_section(sec, raw_title_map, drop_subsequent=False):
    """Render one <sec> as a list of HTML chunks.

    The first chunk starts with ``<h4>{title}</h4>`` and holds the
    section's direct blocks plus its FIRST nested <sec> child's content
    (rendered without a heading, recursively).  Subsequent nested
    <sec> children become their own <h4> sections (if kept) — unless
    ``drop_subsequent`` is set (CASE REPORTS), in which case they are
    dropped entirely, as are the first child's subsequent nested secs.
    """
    title = section_title(sec)
    raw_title = raw_title_map.get(title, title)
    chunks = [f"<h4>{esc(raw_title)}</h4>"]
    chunks.extend(render_blocks(sec))
    nested = [ch for ch in sec if ch.tag == "sec"]
    if not nested:
        return chunks
    first, rest = nested[0], nested[1:]
    chunks.extend(render_section_content(first, raw_title_map,
                                         drop_subsequent=drop_subsequent))
    if drop_subsequent:
        return chunks
    for sub in rest:
        chunks.extend(render_section_or_recurse(sub, raw_title_map))
    return chunks


def render_section_content(sec, raw_title_map, drop_subsequent=False):
    """Content of a <sec> rendered WITHOUT a heading (first-nested rule).

    Direct blocks plus the FIRST nested <sec> child's content
    (recursively); subsequent nested secs become their own <h4> sections
    (unless ``drop_subsequent``).
    """
    chunks = render_blocks(sec)
    nested = [ch for ch in sec if ch.tag == "sec"]
    if not nested:
        return chunks
    first, rest = nested[0], nested[1:]
    chunks.extend(render_section_content(first, raw_title_map,
                                         drop_subsequent=drop_subsequent))
    if drop_subsequent:
        return chunks
    for sub in rest:
        chunks.extend(render_section_or_recurse(sub, raw_title_map))
    return chunks


def render_section_or_recurse(sec, raw_title_map):
    """Render a nested <sec>: as an <h4> section if kept, as a
    recurse-only wrapper if it is a non-kept title-case section, or
    skipped entirely if it is a drop-subtree title."""
    title = section_title(sec)
    if not title:
        return []
    if title in DROP_SUBTREE_TITLES:
        return []
    if title == "CASE REPORTS":
        return render_section(sec, raw_title_map, drop_subsequent=True)
    if is_kept(title):
        return render_section(sec, raw_title_map)
    # Non-kept title-case section (agent wrapper, etc.): no heading, no
    # direct content, and its FIRST nested sec is dropped with its whole
    # subtree (in the flat-regex reading the wrapper's entry swallows
    # its first nested sec, and the entry is not rendered) — this is why
    # agent wrappers' Background sections never appear.  Its SUBSEQUENT
    # nested sections are still recursed into (their Hepatotoxicity /
    # Mechanism / Outcome render as <h4> sections).
    chunks = []
    nested = [ch for ch in sec if ch.tag == "sec"]
    for sub in nested[1:]:
        chunks.extend(render_section_or_recurse(sub, raw_title_map))
    return chunks


def render_top_level(sec, raw_title_map):
    """Render a top-level <sec> of <body> (same rules as nested)."""
    return render_section_or_recurse(sec, raw_title_map)


# ---------------------------------------------------------------------------
# Chapter rendering
# ---------------------------------------------------------------------------

RAW_TITLE_RE = re.compile(r"<title>([^<]+)</title>")


def raw_title_map(raw_text):
    """{decoded title: raw title} for exact h4 rendering (entity-preserving)."""
    mapping = {}
    for m in RAW_TITLE_RE.finditer(raw_text):
        raw = m.group(1).strip()
        mapping.setdefault(htmllib.unescape(raw).strip(), raw)
    return mapping


def render_chapter(root, raw_text):
    """Render one chapter's <body> to an HTML string ('' if nothing)."""
    body = root.find("book-part/body")
    if body is None:
        return ""
    title_map = raw_title_map(raw_text)
    chunks = []
    top_secs = [ch for ch in body if ch.tag == "sec"]
    if not top_secs:
        # Section-less chapter: bare body content under an "Overview" heading.
        blocks = render_blocks(body)
        if blocks:
            chunks.append("<h4>Overview</h4>")
            chunks.extend(blocks)
        return "".join(chunks)
    prev_rendered = False  # whether the previous top-level sec produced output
    for sec in top_secs:
        # "Histologic Images" renders only when the preceding top-level
        # section rendered (observed in all 5 chapters that have it:
        # Acute Hepatitis follows the dropped all-caps "HEPATIC HISTOLOGY
        # OF ACUTE HEPATITIS" and drops it, while the other four follow a
        # rendered "Hepatic Histology ..." / "Representative Cases" and
        # keep it).  The mechanism in the original extractor is not known;
        # this rule reproduces the reference exactly.
        title_el = sec.find("title")
        title = (title_el.text or "").strip() if title_el is not None else ""
        before = len(chunks)
        if title == "Histologic Images" and not prev_rendered:
            continue
        chunks.extend(render_top_level(sec, title_map))
        prev_rendered = len(chunks) > before
    return "".join(chunks)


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
    return nbk, live_title, xml_title, root


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Extract full LiverTox chapter text as HTML.")
    ap.add_argument("--book-dir", default=None,
                    help="Extracted book dir (default: ./data/livertox_NBK547852, "
                         "else /tmp/livertox_book/livertox_NBK547852).")
    ap.add_argument("--data-dir", default="./data",
                    help="Dir for the nbk_map.json cache (default ./data).")
    ap.add_argument("--nbk-map", default=None,
                    help="Optional pre-built title->NBK JSON.")
    ap.add_argument("--out", default="./data/livertox_content.json",
                    help="Output JSON path (default ./data/livertox_content.json).")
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
        nbk, live_title, xml_title, root = got
        with open(path, encoding="utf-8", errors="replace") as fh:
            raw_text = fh.read()
        html = render_chapter(root, raw_text)
        if html:
            out[nbk] = html

    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(out, fh, ensure_ascii=False)

    total = sum(len(v) for v in out.values())
    print(f"Parsed {n_files} .nxml files; chapters with content: {len(out)}; "
          f"total HTML: {total / 1e6:.2f} MB.")
    print(f"Tables rendered: {sum(v.count('<table>') for v in out.values())}; "
          f"refs rendered: {sum(v.count('<p class=\"ref\">') for v in out.values())}; "
          f"figcaps: {sum(v.count('figcap') for v in out.values())}.")
    print(f"Wrote {args.out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
