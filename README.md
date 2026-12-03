# LiverTox Checker — a standalone HTML drug-induced liver injury checker

Build a single, self-contained HTML file that lets anyone check the
hepatotoxicity of a drug, supplement, or Chinese herb — by generic name,
trade name, or Chinese name (traditional, simplified, pinyin) — using the
full text of [LiverTox](https://www.ncbi.nlm.nih.gov/books/NBK547852/)
embedded in the page. No server, no database, no links out: the whole book
travels inside the file.

This repo is written for **another AI agent** to read and reproduce. Every
step is a runnable script, every script is verified against the reference
data it produces, and the three example HTML files are byte-for-byte
reproducible from the template + data by the build scripts.

**Examples** (open in a browser, ~12 MB each, fully offline except LIVE's
optional live fetch):

- [`examples/Liver_Toxicity_Checker_offline.html`](examples/Liver_Toxicity_Checker_offline.html) — the offline checker (1,378 of 1,379 chapters embedded)
- [`examples/Liver_Toxicity_Checker_LIVE.html`](examples/Liver_Toxicity_Checker_LIVE.html) — same, plus live fetching from LiverTox
- [`examples/Liver_Toxicity_Checker_iOS.html`](examples/Liver_Toxicity_Checker_iOS.html) — iOS-tailored version (no external fonts, Add to Home Screen)

## What LiverTox is

LiverTox: *Clinical and Research Information on Drug-Induced Liver Injury*
[Internet]. National Institute of Diabetes and Digestive and Kidney Diseases
(NIDDK). NCBI Bookshelf, book **NBK547852**. It is a free, continuously
updated reference of ~1,379 chapters — one per drug, herb, supplement, or
topic — each assigning the agent a **likelihood score** for causing clinically
apparent liver injury:

| Score | Meaning |
|---|---|
| A | Well-known cause (>50 published cases) |
| B | Highly likely cause |
| C | Probable cause |
| D | Possible cause |
| E | Unlikely cause |
| E\* | Suspected but unproven (distinct from E) |
| X | Cannot be assessed / no single score stated |

A high score means the agent is a *well-documented* cause of liver injury —
it does not mean injury will occur, and a low score does not guarantee safety
in a particular person. Dose, duration, alcohol, viral hepatitis, and
interactions matter.

## How the data is fetched (offline version)

There is **no official API that serves LiverTox chapter text**. The working
route is the NCBI Literature Archive (LitArch) bulk download:

1. `scripts/01_fetch_litarch.py` fetches
   `https://ftp.ncbi.nlm.nih.gov/pub/litarch/file_list.csv`, finds the row
   for `livertox_NBK547852.tar.gz` (path `29/31/livertox_NBK547852.tar.gz`),
   and downloads the tarball (~196 MB) into `data/`. The snapshot used for
   the examples is the book text as of **1 Dec 2026** (tarball last updated
   2026-12-01 02:41:02).
2. The tarball contains one JATS XML file (`.nxml`) per chapter. Extract it
   to a scratch directory (default `/tmp/livertox_book`, ~267 MB, 3,448 files).
   15 files are front matter (TOC, Disclaimer, glossary, …) and are excluded;
   the remaining files are the 1,379 chapters.

Dead ends worth knowing (so you don't re-try them): E-utilities `efetch`
does not support `books` full text (HTTP 400); `esummary` rejects NBK
chapter ids; direct curl to Books pages hits a Google reCAPTCHA from
datacenter IPs; Europe PMC has zero NBK chapter hits; Wayback-archived NCBI
chapter pages are also reCAPTCHA pages.

## Pipeline

```
01_fetch_litarch.py        -> data/livertox_NBK547852.tar.gz
02_extract_scores.py       -> data/livertox_scores.json      (NBK -> {title, score, sentence})
03_extract_content.py      -> data/livertox_content.json     (NBK -> chapter HTML)
04_extract_trades.py       -> data/livertox_trades.json      (NBK -> [trade names])
05_build_zh.py             -> data/livertox_zh.json          (NBK -> {trad, simp, pinyin})
06_fetch_aliases.py        -> data/livertox_aliases_map.json (generic -> [names])
07_extract_preview.py      -> data/livertox_preview.json     (NBK -> {pattern, latency, preview})
08_extract_categories.py   -> data/livertox_drugclass.json + data/livertox_cats.json
build_offline.py           -> the offline standalone HTML
build_live.py              -> the LIVE HTML (from the offline HTML)
build_ios.py               -> the iOS HTML (from the offline HTML)
```

Run them in order; each script takes `--help` and prints a summary of what
it produced. The `data/` directory is **not committed** — it is generated at
build time (see `data/README.md`).

### 2. Likelihood scores — `02_extract_scores.py`

Each chapter's **Hepatotoxicity** section contains a sentence of the form
`Likelihood score: X (description).` The parser:

- requires the letter to be a standalone token;
- handles the `, drug: X` variant;
- treats `[H]`/`[HD]` suffixes as "high-dose" — the base letter is the score;
- collapses `D*` to `D`, but keeps `E*` as a real distinct score;
- leaves ambiguous chapters as `null` (206 of them; e.g. Beta-2 Adrenergic
  Agonists, SGLT2 Inhibitors, Triptans, Vitamin B; Jin Bu Huan is `null`
  because it "cannot be assessed").

Verified: **1,378 chapters mapped, 1,172 with a score** — A 108, B 115,
C 152, D 173, E 426, E\* 198. (The shipped `LIVERTOX_SCORES` map carries
1,169: three entries with malformed sentence formats — Covid-19 Monoclonal
Antibodies, Diflunisal, Trace Elements and Metals — are excluded there; see
`build_offline.py`.) Spot-checks: Atorvastatin A, Metformin B, Ibuprofen A,
Amoxicillin B, Chaparral B.

### 3. Full chapter text — `03_extract_content.py`

Extracts each chapter's sections as HTML, in order: OVERVIEW, Background,
Hepatotoxicity, Mechanism of Injury, Outcome and Management, CASE REPORTS,
PRODUCT INFORMATION, CHEMICAL FORMULA AND STRUCTURE, CITED REFERENCES,
ANNOTATED BIBLIOGRAPHY, OTHER REFERENCE LINKS. Details that matter:

- **Introduction** is nested inside OVERVIEW in the XML — its text is kept
  as a plain paragraph under the OVERVIEW heading (the live parser renders
  it with its own `<h5>` heading; see below).
- **CASE REPORTS** keep their nested Key Points / Laboratory Values / Comment
  structure, and lab tables are rendered as real `<table>` elements.
- **CHEMICAL FORMULA AND STRUCTURE** is a table (drug, CAS registry number,
  molecular formula as literal text, e.g. `C33-H35-F-N2-O5`); empty
  graphic/image cells render as `[structure diagram]`. Chapter images
  themselves (structure diagrams, histology photos) are **not** embedded —
  only captions and descriptions.
- **Figure captions** and long descriptions become `<p class="figcap">`.
- All links are stripped (see "No hyperlinks" below); `<related-object>`
  elements (chapter cross-links) and `<disp-formula>` elements are dropped.
- The **8 section-less topic chapters** (Antithyroid Agents, Clinical
  Outcomes, Categorization of the Likelihood…, Immunological Features, Liver
  Biopsy, Phenotypes…, Severity Grading…, Causality Assessment Tools) have
  bare `<p>`/`<list>`/`<table>` in `<body>` with no `<sec>` wrappers — they
  are rendered under an "Overview" heading (bare-body fallback).
- **Marstacimab (NBK626170) is the only chapter with no text**: it was added
  after the 1 Dec 2026 snapshot, so no `.nxml` exists for it. It is listed
  but has no embedded text; the LIVE version is its only route.

Verified: **1,378/1,378 chapters, 0 diffs** against the reference;
~1,334 tables, ~35,964 references, 22 figure captions. Atorvastatin's
rendered plain text is exactly **132,140 characters** — a useful regression
check for any re-implementation.

### 4. Trade names — `04_extract_trades.py`

Parsed from each chapter's PRODUCT INFORMATION section ("Representative
Trade Names"). Verified: **1,100 chapters, 1,418 names** (Lipitor,
Zovirax, Coumadin, Plavix, Prozac, Zoloft, …).

### 5. Chinese names — `05_build_zh.py`

`{trad, simp, pinyin}` (pinyin without tones) for the **41 chapter-backed
herbal entries** (e.g. Cinnamon 肉桂/Rou Gui, Ginger 生薑/Sheng Jiang,
Cordyceps 冬蟲夏草/Dong Chong Xia Cao, Astragalus 黃芪/Huang Qi). The mapping
is hand-curated and lives as a table in the script, keyed by NBK.

### 6. Extra generic/trade names — `06_fetch_aliases.py`

LiverTox alone does not list every trade name. Two keyless sources fill the
gap (verified live, ~9 min for the full run, checkpointed/resume-safe):

- **PubChem PUG REST** synonyms
  (`/rest/pug/compound/name/<name>/synonyms/JSON`) — validated by requiring
  the queried generic to appear in the returned synonyms, regex-filtered,
  capped at 40 names per drug. 11,795 names.
- **RxNav** `drugs.json` FDA brand names. 2,337 names.

Merged: **1,005 generics, 14,090 names**. This is how Paracetamol /
Doliprane / Panadol find Acetaminophen, Nurofen / Brufen find Ibuprofen,
Rifampicin finds Rifampin, and so on. (Xanax → Alprazolam, Valium →
Diazepam, Neurontin → Gabapentin, Lyrica → Pregabalin resolve through the
chapter trade names instead, and are correctly deduped out of the alias
list.) One manual alias is added in the build: **Escitalopram → Citalopram**
(Escitalopram has no chapter of its own; it is covered inside the
Citalopram chapter).

### 7. Latency / pattern pre-fill — `07_extract_preview.py`

The result cards pre-fill **Typical latency**, **Pattern of injury**, and one
preview sentence from the chapter text — but only from **narrative sections**
(Hepatotoxicity, OVERVIEW, Background, Outcome and Management, Mechanism of
Injury). Searching the whole chapter caused false positives from reference
annotations, so references/bibliography and case reports are excluded.

- Pattern is a short label from the best sentence containing
  hepatocellular/cholestatic/mixed plus a context word
  (pattern|enzyme|injury|hepatitis), skipping carcinoma/cancer sentences and
  sentences starting with "(": "Hepatocellular", "Cholestatic", "Mixed",
  "Hepatocellular or cholestatic", "Hepatocellular (sometimes mixed)",
  "Cholestatic (sometimes mixed)", "Hepatocellular, cholestatic or mixed".
- Latency is a short phrase: a time range → "X–Y unit", else "Within N unit"
  / "After N unit".
- Chapters with no reported liver injury get pattern "No liver injury
  reported", latency "Not applicable", preview "". One-sided results get the
  other field = "Not stated".

Verified: **875 entries; pattern 524, latency 460, both 344, preview
sentences 640, no-injury 235**. The 92 hand-written detailed entries are
never overwritten. The remaining 503 chapters honestly keep "See the full
chapter below" — the chapter states no typical latency/pattern.

### 8. Browse categories — `08_extract_categories.py`

Each chapter's **Drug Class** paragraph (`<p>Drug Class: …</p>`, whose
`<related-object>` texts name the classes, e.g. Linagliptin →
["Antidiabetic Agents", "Incretin-Based Drugs"]) is mapped by keyword to 9
browse categories. Class chapters with no Drug Class line fall back to
classifying their title; a small manual-override table covers the
stragglers (GLP-1 Analogues → Endocrine, Amantadine/Baloxavir →
Antibiotic/Antimicrobial, Dragon's Blood/Lion's Mane → Herb, …). Topic
chapters that are not drugs keep "LiverTox chapter".

Verified: **1,349 chapters categorized** — Endocrine / Metabolic 48,
Antibiotic / Antimicrobial 194, Cardiovascular / Lipid 134, Analgesic /
NSAID 64, Antiepileptic / Neurologic 86, Psychiatric 82,
Immunosuppressant / Oncology 327, Herb / TCM / Supplement 121, Other drug
293. Only 29 topic chapters keep "LiverTox chapter". This is what makes
Linagliptin, Metformin, and Sitagliptin appear under Endocrine / Metabolic
in the browse filter.

## Building the offline HTML — `build_offline.py`

```
python3 scripts/build_offline.py \
  --template template/Liver_Toxicity_Checker_TEMPLATE.html \
  --data-dir data --output Liver_Toxicity_Checker_offline.html
```

One consolidated build from the template + all data JSONs. What it does, in
order:

1. Injects `LIVERTOX_SCORES` and uses it in the merge IIFE (the 92
   hand-written entries keep their own scores, refreshed to the December
   2026 text — 45 changed, e.g. Metformin E\*→B, Ibuprofen D→A,
   Atorvastatin B→A, Amoxicillin D→B, Chaparral A→B).
2. Embeds the chapter text as `LIVERTOX_CONTENT_B64` — gzip (level 9) +
   base64, decompressed once at load via `DecompressionStream('gzip')` into
   `LIVERTOX_CONTENT` (promise `LIVERTOX_CONTENT_READY`), with
   `LIVERTOX_CONTENT_INDEX` (nbk→1) gating the "not included" message.
   **The merge IIFE must use `LIVERTOX_CONTENT_INDEX`, never
   `LIVERTOX_CONTENT`** — it is null at parse time and a direct dereference
   breaks the whole page.
3. Injects `LIVERTOX_TRADES`, `LIVERTOX_ZH`, `LIVERTOX_ALIASES` (incl. the
   Escitalopram manual alias) and wires them into the merge push.
4. Injects `LIVERTOX_PREVIEW` and pre-fills pattern/latency on the cards.
5. Adds `collapseChapterSections(body)`: every top-level `<h4>` section
   except OVERVIEW is wrapped in a closed `<details class="lt-sec">`
   (summary = section title); if a chapter has no Overview, its first
   section stays open instead. The "OTHER REFERENCE LINKS" section is
   dropped (it holds only two stripped link labels with no usable references
   behind them), as is any section with no content. The ▸/▾ markers are
   **literal characters** in the CSS — CSS does not understand `\u25b8`
   escapes, and using them renders the literal text "u25b8" (a real bug we
   shipped once).
6. Applies the current UI state: "Interpret with care" as small muted footer
   text (not a highlighted box); "Load example" buttons and demo lists
   removed; heading reads "for multiple agents at once"; browse clicks
   toggle select/de-select in place without scrolling — a selected drug shows
   a ✓ after its name and a bold 2px border, with **no** background tint.

**Reproducibility is exact.** The embedded gzip blob is produced with a
pinned mtime (`gzip.compress(..., mtime=1796308361)`, the original build's
timestamp), so the build reproduces `examples/Liver_Toxicity_Checker_offline.html`
**byte-for-byte** (verified with `cmp`). The decompressed content is
`json.dumps(content, ensure_ascii=False, separators=(',',':'))`. A few
literal `\u2014`/`\u201c`/`\u2019` six-character sequences in the file are
intentional (they are part of the template's text, not real escapes) — see
the script header.

The template itself is never modified: it is the user's original
100,179-byte file, copied to `template/` as the starting point. Its
`AGENTS` (92 entries), `CHAPTERS` (1,379 pairs), search (`findMatches` over
generic, category, score, trade, Chinese, and alias names), and card layout
are preserved; the build only adds data and the features above.

## The LIVE version — `build_live.py` + `scripts/live_module.js`

```
python3 scripts/build_live.py --input Liver_Toxicity_Checker_offline.html \
  --module scripts/live_module.js --output Liver_Toxicity_Checker_LIVE.html
```

When a chapter is opened, the LIVE version fetches the **current** chapter
from NCBI Books (`?report=xml` — JATS XML, parsed in-page by
`live_module.js`, a JS port of the Python extractor: same sections, tables,
refs, figure captions, links stripped; the Introduction is rendered with its
own `<h5>` heading) and falls back to a public CORS proxy (allorigins), then
to the embedded 1 Dec 2026 snapshot. Each chapter is labelled "Live ·
fetched from LiverTox on [date time]" or "Snapshot · LiverTox text as of
1 Dec 2026 — live fetch unavailable".

- **Snapshot-first**: the embedded snapshot renders immediately ("checking
  for a live update…") and is swapped for live text when it arrives.
- **Hedged fetch**: the direct NCBI request starts at once; if unanswered
  after 1.5 s the proxy starts too; first valid chapter wins (the other is
  aborted); 8 s per-attempt timeout; a parsed chapter is valid only if its
  plain text is > 100 chars.
- **Prefetch**: after the result list renders, live fetches start in the
  background for the selected agents' chapters (max 5, deduped).
- A `#liveStatus` pill checks the LitArch `file_list.csv` (which sends
  `Access-Control-Allow-Origin: *`) and reports the book version / a newer
  version.
- `chapterHtml` always renders a `<details>` panel whenever an nbk exists,
  so Marstacimab (no snapshot text) can still be fetched live.

**Honest limit — read this before relying on the live path.** NCBI serves a
reCAPTCHA to datacenter IPs, so the live fetch was verified only with
**mocked fetch** (real Atorvastatin XML from the tarball + a synthetic
Marstacimab document), never against the real site from a datacenter IP.
From the sandbox, allorigins returned HTTP 522, codetabs HTTP 522, and
corsproxy.io needs an API key. On a residential/phone network it may work;
if NCBI blocks that network too, the reliable live route is a tiny
server-side proxy on your own VM (not built here). The build itself is
verified: it reproduces `examples/Liver_Toxicity_Checker_LIVE.html`
byte-for-byte.

Lesson encoded in `build_live.py`: the toggle-listener replacement is done
by boundary regex, not verbatim match (the verbatim match broke twice), and
the script asserts the v6 footer pre-fill sentence survives the rebuild (a
rebuild once silently dropped it).

## The iOS version — `build_ios.py`

```
python3 scripts/build_ios.py --input Liver_Toxicity_Checker_offline.html \
  --output Liver_Toxicity_Checker_iOS.html
```

iOS Files opens HTML in Quick Look, which does **not** run JavaScript, and
the stock file's Google Fonts links are render-blocking external requests.
The iOS build, from the offline file:

- removes the Google Fonts links; system font stack (`-apple-system` /
  San Francisco + PingFang TC);
- adds iOS web-app meta tags (`apple-mobile-web-app-capable`, title,
  `theme-color`) so Add to Home Screen runs it fullscreen like an app;
- adds a dismissible iOS-only help card (Share → Open in Safari → Add to
  Home Screen);
- adds a `<noscript>` instruction box that **is** visible in the
  WhatsApp/Files Quick Look preview (where JavaScript never runs), telling
  the recipient exactly what to do;
- adds a `DecompressionStream` guard — it needs iOS 16.4+, and shows a
  clear message on older iOS instead of a blank page.

Fully self-contained: zero external URLs, works offline. Verified with an
iOS user agent (content loads, help card shows, chapter opens, browse toggle
works). **WhatsApp caveat:** tapping the file in WhatsApp opens a Quick
Look preview that cannot run JavaScript, so the checker cannot work from
the tap alone — the recipient must tap Share → Open in Safari (one extra
step), then it works fully.

## The no-hyperlinks rule

The checker contains **zero `<a>` tags**. Nothing links out to LiverTox or
NCBI; all chapter content renders inside the result card. (The only
`ncbi.nlm.nih.gov` strings anywhere are the two `fetch()` endpoint URLs
inside the LIVE file's JavaScript — fetch endpoints, not hyperlinks.) This is
a deliberate design choice: the file is meant to be forwarded and used
standalone.

## Rebuild order

```
01 → 02 → 03 → 04 → 05 → 06 → 07 → 08 → build_offline → build_live / build_ios
```

`build_live.py` and `build_ios.py` both take the offline HTML as input, so
rebuilding the offline file means rebuilding both of them afterwards — and
re-checking that the footer pre-fill sentence survives in the LIVE file.

To check whether the book has a newer snapshot, re-run
`01_fetch_litarch.py` and compare the tarball's last-updated timestamp
against 2026-12-01 02:41:02. (Last freshness check due: 5 Jan 2027.)

## Verification summary

| Artifact | Verification |
|---|---|
| `01`–`08` extraction scripts | Each reproduces its reference JSON with **0 diffs** (scores 1,378/1,378; content 1,378/1,378 + Atorvastatin 132,140 chars; trades 1,100/1,100; zh 41/41; aliases 1,005/1,005 live; preview 875/875; categories 1,349/1,349) |
| `build_offline.py` | Output **byte-identical** to the example offline file; `node --check` clean; embedded content decompresses to 1,378 chapters |
| `build_live.py` | Output **byte-identical** to the example LIVE file; `node --check` clean |
| `build_ios.py` | Output **byte-identical** to the example iOS file; 0 Google Fonts refs, 0 `<a href` |

## License

MIT — see [LICENSE](LICENSE). The LiverTox chapter text embedded in the
examples is reproduced from LiverTox (NIDDK, NCBI Bookshelf NBK547852);
see `data/README.md`.
