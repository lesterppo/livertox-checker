#!/usr/bin/env python3
"""08_extract_categories.py — Extract LiverTox drug classes and browse categories.

What it does
------------
Parses every chapter ``.nxml`` file of the extracted LiverTox book (LitArch
snapshot, NBK547852) and produces two maps:

* drug-class map: NBK -> [drug-class names] (from the chapter's
  "Drug Class:" paragraph).
* category map: NBK -> one of the 9 browse categories, by classifying the
  drug classes (then the chapter title) with keyword rules.

Drug-class extraction (reverse-engineered from the reference data)
--------------------------------------------------------------------
The extraction works on the RAW file text with regex (not a parsed XML
tree), because the reference values carry raw-text artefacts: related-object
texts keep their internal newlines (``Antiinfective\\nAgents``,
``Penicillin\\n(Penicillinase-Resistant)``) and even a literal character
reference (``Sj&#x000f6;gren Syndrome Agents, Cholinergic Agents``).  A
parsed-XML extraction would decode those and differ from the reference.

* Find the first ``<p>Drug Class:(.*?)</p>`` (bare ``<p>`` only, DOTALL,
  non-greedy).  A bare-``<p>`` requirement is what skips the 9 class
  chapters whose "Drug Class:" paragraph is a PubMed excerpt
  (``<p content-type="pubmed-excerpt">``): Statins, Incretin-Based Drugs,
  Cytotoxic Antibiotics, Bile Acid Resins or Sequestrants,
  Thiazolidinediones, Alpha Glucosidase Inhibitors, Glucagon-Like
  Peptide-1 (GLP-1) Analogues, Pyrimidine Analogues and Tumor Necrosis
  Factor Antagonists.  Those chapters get their category from the title
  fallback instead.
* From the captured paragraph, take the ``<related-object>`` texts
  verbatim (leading/trailing whitespace stripped, internal whitespace
  kept).  They are NOT split on commas or semicolons
  (``Opioids, Opioid Antagonists`` and ``Sedatives and Hypnotics; Drugs
  for Insomnia`` are each a single class name).
* If the paragraph has no related-objects, take the plain text after
  "Drug Class:" (tags stripped, whitespace collapsed) as ONE class name
  (``Antidotes, Toxicological Emergency`` stays one name — it is not
  split on the comma).  86 chapters use this form.
* Take the FIRST "Drug Class:" paragraph in the file (multi-agent
  chapters: Pentamidine -> ``Antifungal Agents`` (not the second
  paragraph's ``Anthelmintic Agents``); SERMS -> ``Antineoplastic
  Agents``).
* Three chapters are excluded explicitly (see ``DC_EXCLUDE``): Lion's
  Mane, Dragon's Blood and REGN-EB3.  Their "Drug Class:" paragraphs are
  ordinary bare ``<p>`` paragraphs in narrative sections, yet the
  reference drug-class map has no entry for them, and no structural rule
  in the XML separates them from the 1,258 included chapters (section,
  position, nesting, "Other names:" paragraph, related-object/plain-text
  mix and rendered-HTML heading were all checked and do not separate
  them).  They are listed explicitly here so the output matches the
  reference; their categories come from the title fallback / overrides.

Category classification (reverse-engineered from the reference data)
----------------------------------------------------------------------
* ``classify_class(text)``: lowercase the text, then check the
  CLASS_KEYWORDS in category order; the first category whose keyword
  occurs as a substring wins; None if no keyword matches.  Whitespace
  is NOT normalised, so a newline inside a class name breaks a
  multi-word keyword: ``Muscle\nRelaxants`` -> no match (Other drug),
  while ``Muscle Relaxants`` (chapter title) -> Analgesic / NSAID.
  Category order (precedence): Endocrine / Metabolic, Antibiotic /
  Antimicrobial, Analgesic / NSAID, Cardiovascular / Lipid, Antiepileptic
  / Neurologic, Immunosuppressant / Oncology, Psychiatric, Herb / TCM /
  Supplement.  (Antiepileptic before Oncology: ``Antineoplastic Agents;
  Multiple Sclerosis Agents`` -> Antiepileptic / Neurologic.)
* The title fallback runs ONLY for chapters with NO drug class at all.
  A chapter whose classes do not match any keyword is "Other drug",
  even if its title contains a keyword: Penicillin G and V (class
  ``Penicillins (First Generation)``) -> Other drug, while the class
  chapter titled "Penicillins" -> Antibiotic / Antimicrobial; the
  Corticosteroids chapter (class ``COVID-19 Drugs``) -> Other drug,
  while a drug whose class IS ``Corticosteroids`` -> Endocrine /
  Metabolic.
* ``classify_title(text)``: same, but with the richer TITLE_KEYWORDS
  (the class list plus the class-name stems the title fallback needs,
  e.g. aminoglycoside, cephalosporin, penicillin, carbapenem,
  tetracycline, fluoroquinolone, gout, glucosidase, thiazolidinedione,
  antiandrogen, bile acid, adrenergic, diuretic, estrogen, antibiot,
  parkinson).  The two lists differ deliberately: a drug whose class is
  "Aminoglycosides" is "Other drug" (Plazomicin, Tobramycin, Neomycin,
  Gentamicin, Amikacin), while the class chapter titled "Aminoglycosides"
  is "Antibiotic / Antimicrobial"; "Parkinson Disease Agents" as a class
  is "Other drug" (Entacapone, Tolcapone, Levodopa, Opicapone,
  Istradefylline) but as a chapter title is Antiepileptic / Neurologic
  (the class keyword is "antiparkinson", not "parkinson").
* Deliberate non-keywords (a class/title containing them is NOT
  classified by them): "cardiovascular" (``Cardiovascular Agents`` ->
  Other drug), "kinase" (``Protein Kinase Inhibitors`` -> Other drug),
  "anesthetic" (``Anesthetics, General`` -> Other drug), "hormonal"
  (``Hormonal Agents`` -> Other drug; the keyword is "hormone", which
  "hormonal" does not contain), "antiinflammatory" (``Antiinflammatory
  Agents;`` -> Other drug; ``Nonsteroidal Antiinflammatory Drugs`` is
  Analgesic via "nonsteroidal"/"nsaid").  Conversely "antilip" covers
  both ``Antilipemic Agents`` and ``Antilipidemic Agents`` ->
  Cardiovascular / Lipid, and "contracept" makes ``Obstetrical and
  Gynecological Agents, Emergency Contraceptive Agents`` -> Endocrine /
  Metabolic (while ``Obstetrical and Gynecological Agents`` alone ->
  Other drug).
* Manual overrides (by chapter title, checked first): Amantadine,
  Baloxavir, Peramivir, Nucleoside Analogues -> Antibiotic /
  Antimicrobial; Glucagon-Like Peptide-1 (GLP-1) Analogues -> Endocrine /
  Metabolic; Halogenated Anesthetics, Pharmacokinetic Enhancers,
  Eluxadoline, Naldemedine -> Other drug; Droxidopa -> Cardiovascular /
  Lipid; Central Nervous System (CNS) Stimulants -> Psychiatric;
  Dragon's Blood, Lion's Mane -> Herb / TCM / Supplement.
* Per chapter: the first drug class (in list order) that classifies
  wins; if the chapter has drug classes but none classifies, "Other
  drug"; if it has no drug class, the manual override (below), then the
  title classification, then "Other drug".
* The category map covers 1,349 chapters.  The other 29 chapters
  (``TOPIC_EXCLUDE``) are absent: they have no drug class and no title
  keyword, and the reference leaves them out — in the HTML checker they
  keep the default "LiverTox chapter" label
  (``LIVERTOX_CATS[c[1]]||"LiverTox chapter"``).  They are listed
  explicitly here (22 phenotype/topic chapters + 7 drug chapters);
  no structural rule in the XML separates them from the included
  chapters, so the list is the faithful reproduction of the reference.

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
- JSON dict ``NBK -> [drug-class names]`` (``--out-drugclass``).
- JSON dict ``NBK -> category`` (``--out-cats``).

Usage
-----
    python3 08_extract_categories.py [--book-dir DIR] [--data-dir DIR]
        [--out-drugclass FILE] [--out-cats FILE]

Verification status
-------------------
Verified 2026-12-04 against ``livertox_drugclass.json`` and
``livertox_cats.json`` (see final report for counts). Spot-checks:
Linagliptin NBK548554, Sitagliptin NBK548083, Metformin NBK548726 ->
Endocrine / Metabolic; Atorvastatin NBK548236 -> Cardiovascular / Lipid.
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

# First bare "<p>Drug Class: ... </p>" in the raw file text (DOTALL).
DC_PARA_RE = re.compile(r"<p>Drug Class:(.*?)</p>", re.S)
RELATED_OBJECT_RE = re.compile(r"<related-object[^>]*>(.*?)</related-object>", re.S)
TAG_RE = re.compile(r"<[^>]+>")

# Categories in precedence order (first keyword match wins).
CATEGORIES = [
    "Endocrine / Metabolic",
    "Antibiotic / Antimicrobial",
    "Analgesic / NSAID",
    "Cardiovascular / Lipid",
    "Antiepileptic / Neurologic",
    "Immunosuppressant / Oncology",
    "Psychiatric",
    "Herb / TCM / Supplement",
]

# (keyword, category) in precedence order, for drug-class names.
CLASS_KEYWORDS = [
    ("antidiabet", "Endocrine / Metabolic"),
    ("diabet", "Endocrine / Metabolic"),
    ("incretin", "Endocrine / Metabolic"),
    ("insulin", "Endocrine / Metabolic"),
    ("thyroid", "Endocrine / Metabolic"),
    ("hormone", "Endocrine / Metabolic"),
    ("androgen", "Endocrine / Metabolic"),
    ("estrogen", "Endocrine / Metabolic"),
    ("corticosteroid", "Endocrine / Metabolic"),
    ("osteoporosis", "Endocrine / Metabolic"),
    ("gonadotropin", "Endocrine / Metabolic"),
    ("growth hormone", "Endocrine / Metabolic"),
    ("contracept", "Endocrine / Metabolic"),
    ("antiinfect", "Antibiotic / Antimicrobial"),
    ("antibacter", "Antibiotic / Antimicrobial"),
    ("antifung", "Antibiotic / Antimicrobial"),
    ("antivir", "Antibiotic / Antimicrobial"),
    ("antitubercul", "Antibiotic / Antimicrobial"),
    ("antimalar", "Antibiotic / Antimicrobial"),
    ("anthelmintic", "Antibiotic / Antimicrobial"),
    ("nsaid", "Analgesic / NSAID"),
    ("analges", "Analgesic / NSAID"),
    ("opioid", "Analgesic / NSAID"),
    ("migraine", "Analgesic / NSAID"),
    ("nonsteroidal", "Analgesic / NSAID"),
    ("muscle relaxant", "Analgesic / NSAID"),
    ("antihypertens", "Cardiovascular / Lipid"),
    ("antilip", "Cardiovascular / Lipid"),
    ("statin", "Cardiovascular / Lipid"),
    ("antiarrhythm", "Cardiovascular / Lipid"),
    ("antithrombot", "Cardiovascular / Lipid"),
    ("anticoagul", "Cardiovascular / Lipid"),
    ("beta-adrenergic", "Cardiovascular / Lipid"),
    ("calcium channel", "Cardiovascular / Lipid"),
    ("angiotensin", "Cardiovascular / Lipid"),
    ("diuretic", "Cardiovascular / Lipid"),
    ("cardiac glycoside", "Cardiovascular / Lipid"),
    ("anticonvuls", "Antiepileptic / Neurologic"),
    ("antiepilept", "Antiepileptic / Neurologic"),
    ("antiparkinson", "Antiepileptic / Neurologic"),
    ("multiple sclerosis", "Antiepileptic / Neurologic"),
    ("alzheimer", "Antiepileptic / Neurologic"),
    ("anticholinergic", "Antiepileptic / Neurologic"),
    ("antineoplast", "Immunosuppressant / Oncology"),
    ("monoclonal antibod", "Immunosuppressant / Oncology"),
    ("immunosuppress", "Immunosuppressant / Oncology"),
    ("chemotherap", "Immunosuppressant / Oncology"),
    ("antirheumatic", "Immunosuppressant / Oncology"),
    ("antidepress", "Psychiatric"),
    ("antipsychot", "Psychiatric"),
    ("anxiolyt", "Psychiatric"),
    ("sedative", "Psychiatric"),
    ("adhd", "Psychiatric"),
    ("herbal", "Herb / TCM / Supplement"),
    ("dietary supplement", "Herb / TCM / Supplement"),
    ("vitamin", "Herb / TCM / Supplement"),
]

# Extra keywords used only for chapter titles (the class fallback needs
# the class-name stems; the class classifier deliberately lacks them).
TITLE_EXTRA_KEYWORDS = [
    ("aminoglycoside", "Antibiotic / Antimicrobial"),
    ("cephalosporin", "Antibiotic / Antimicrobial"),
    ("penicillin", "Antibiotic / Antimicrobial"),
    ("carbapenem", "Antibiotic / Antimicrobial"),
    ("macrolide", "Antibiotic / Antimicrobial"),
    ("tetracycline", "Antibiotic / Antimicrobial"),
    ("fluoroquinolone", "Antibiotic / Antimicrobial"),
    ("sulfonamide", "Antibiotic / Antimicrobial"),
    ("antibiot", "Antibiotic / Antimicrobial"),
    ("gout", "Analgesic / NSAID"),
    ("glucosidase", "Endocrine / Metabolic"),
    ("thiazolidinedione", "Endocrine / Metabolic"),
    ("antiandrogen", "Endocrine / Metabolic"),
    ("bile acid", "Cardiovascular / Lipid"),
    ("adrenergic", "Cardiovascular / Lipid"),
    ("parkinson", "Antiepileptic / Neurologic"),
]

TITLE_KEYWORDS = CLASS_KEYWORDS + TITLE_EXTRA_KEYWORDS

# Manual overrides by chapter (Bookshelf) title.
OVERRIDES = {
    "Amantadine": "Antibiotic / Antimicrobial",
    "Baloxavir": "Antibiotic / Antimicrobial",
    "Peramivir": "Antibiotic / Antimicrobial",
    "Nucleoside Analogues": "Antibiotic / Antimicrobial",
    "Glucagon-Like Peptide-1 (GLP-1) Analogues": "Endocrine / Metabolic",
    "Halogenated Anesthetics": "Other drug",
    "Pharmacokinetic Enhancers": "Other drug",
    "Eluxadoline": "Other drug",
    "Naldemedine": "Other drug",
    "Droxidopa": "Cardiovascular / Lipid",
    "Central Nervous System (CNS) Stimulants": "Psychiatric",
    "Dragon’s Blood": "Herb / TCM / Supplement",
    "Lion’s Mane": "Herb / TCM / Supplement",
}

# Chapters whose "Drug Class:" paragraph the reference drug-class map
# does not use (see the header: no structural rule separates them).
DC_EXCLUDE_TITLES = {
    "Lion’s Mane",
    "Dragon’s Blood",
    "REGN-EB3 – Atoltivimab, Maftivimab, Odesivimab: Short Chapter",
}

# Chapters absent from the reference category map (the 29 topic chapters
# that keep the "LiverTox chapter" label in the HTML checker UI).
TOPIC_EXCLUDE_TITLES = {
    "Acute Fatty Liver with Lactic Acidosis and Hepatic Dysfunction",
    "Acute Hepatic Necrosis",
    "Acute Hepatitis",
    "Acute Liver Failure",
    "Autoimmune Hepatitis",
    "Bland Cholestasis",
    "Causality",
    "Causality Assessment Tools",
    "Cholestatic Hepatitis",
    "Chronic Hepatitis",
    "Cirrhosis",
    "Clinical Outcomes",
    "Enzyme Elevations Without Jaundice",
    "Immunoallergic Hepatitis",
    "Immunological Features",
    "Liver Biopsy",
    "Liver Tumors",
    "Mixed Hepatitis",
    "Nodular Regenerative Hyperplasia",
    "Nonalcoholic Fatty Liver",
    "Plecanatide",
    "Prucalopride",
    "Pyrimidine Analogues",
    "REGN-EB3 – Atoltivimab, Maftivimab, Odesivimab: Short Chapter",
    "Salicylates",
    "Sinusoidal Obstruction Syndrome (Veno-occlusive Disease)",
    "Tibolone",
    "Trace Elements and Metals",
    "Vanishing Bile Duct Syndrome",
}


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


def extract_drug_classes(raw_text):
    """Drug-class list from the first bare '<p>Drug Class: ... </p>'.

    Returns [] when there is no such paragraph.  Related-object texts are
    taken verbatim (internal whitespace kept); without related-objects the
    plain text after "Drug Class:" is a single class name.
    """
    m = DC_PARA_RE.search(raw_text)
    if not m:
        return []
    group = m.group(1)
    names = [ro.strip() for ro in RELATED_OBJECT_RE.findall(group)]
    names = [n for n in names if n]
    if names:
        return names
    plain = re.sub(r"\s+", " ", TAG_RE.sub("", group)).strip()
    return [plain] if plain else []


def classify(text, keywords):
    """First matching (keyword, category) in precedence order, else None.

    The text is lowercased only — whitespace is NOT normalised, so a
    newline inside a class name (``Muscle\\nRelaxants``) breaks a
    multi-word keyword and the class stays unclassified, while the
    plain ``Muscle Relaxants`` (chapter title) matches it.
    """
    low = text.lower()
    for keyword, category in keywords:
        if keyword in low:
            return category
    return None


def categorize(live_title, classes):
    """Category for one chapter.

    Drug classes first (in list order); the title fallback runs ONLY for
    chapters with no drug class at all — a chapter whose classes do not
    match any keyword is "Other drug", even if its title contains a
    keyword (e.g. Penicillin G and V, class ``Penicillins (First
    Generation)`` -> Other drug, while the class chapter titled
    "Penicillins" -> Antibiotic / Antimicrobial).
    """
    for cls in classes:
        cat = classify(cls, CLASS_KEYWORDS)
        if cat is not None:
            return cat
    if classes:
        return "Other drug"
    if live_title in OVERRIDES:
        return OVERRIDES[live_title]
    cat = classify(live_title, TITLE_KEYWORDS)
    if cat is not None:
        return cat
    return "Other drug"


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Extract LiverTox drug classes and browse categories.")
    ap.add_argument("--book-dir", default=None,
                    help="Extracted book dir (default: ./data/livertox_NBK547852, "
                         "else /tmp/livertox_book/livertox_NBK547852).")
    ap.add_argument("--data-dir", default="./data",
                    help="Dir for the nbk_map.json cache (default ./data).")
    ap.add_argument("--nbk-map", default=None,
                    help="Optional pre-built title->NBK JSON.")
    ap.add_argument("--out-drugclass", default="./data/livertox_drugclass.json",
                    help="Output JSON path for the drug-class map.")
    ap.add_argument("--out-cats", default="./data/livertox_cats.json",
                    help="Output JSON path for the category map.")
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

    drugclass = {}
    cats = {}
    n_files = 0
    for path in sorted(glob.glob(os.path.join(book_dir, "*.nxml"))):
        n_files += 1
        got = chapter_title_and_nbk(path, mapping)
        if got is None:
            continue  # front matter / unmapped file
        nbk, live_title, xml_title, book_part = got
        with open(path, encoding="utf-8", errors="replace") as fh:
            raw_text = fh.read()
        if live_title in DC_EXCLUDE_TITLES:
            classes = []
        else:
            classes = extract_drug_classes(raw_text)
        if classes:
            drugclass[nbk] = classes
        if live_title not in TOPIC_EXCLUDE_TITLES:
            cats[nbk] = categorize(live_title, classes)

    for out_path, data in ((args.out_drugclass, drugclass), (args.out_cats, cats)):
        outdir = os.path.dirname(os.path.abspath(out_path))
        os.makedirs(outdir, exist_ok=True)
        with open(out_path, "w") as fh:
            json.dump(data, fh, indent=1, sort_keys=True, ensure_ascii=False)

    dist = collections.Counter(cats.values())
    print(f"Parsed {n_files} .nxml files; drug-class map: {len(drugclass)} chapters; "
          f"category map: {len(cats)} chapters.")
    print("Category distribution:", dict(sorted(dist.items())))
    print(f"Wrote {args.out_drugclass} and {args.out_cats}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
