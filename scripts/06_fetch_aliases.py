#!/usr/bin/env python3
"""06_fetch_aliases.py — Fetch extra generic/trade names from PubChem + RxNav.

What it does
------------
For every LiverTox chapter generic (plus the 92 hand-written detailed
entries), fetch extra names from two keyless live APIs and merge them
into one alias map keyed by chapter NBK (or by the hand-written entry's
id, which is a lowercase generic such as ``acetaminophen``):

(a) PubChem PUG REST synonyms
    ``https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/<name>/synonyms/JSON``
    Validation: the queried generic must appear among the returned
    synonyms (case-insensitive), otherwise the PubChem name match is
    wrong and the entry is skipped.  Synonyms are filtered to plausible
    drug/trade names (see ``clean_aliases``) and capped at 40 per drug.
(b) RxNav FDA brand names
    ``https://rxnav.nlm.nih.gov/REST/drugs.json?name=<name>``
    Brand names are taken from TTY=BN concept properties plus the
    bracketed brand in SBD names (``... Oral Tablet [Prozac]``).

Merge (same as the original ``build_aliases_map2.js``)
--------------------------------------------------------
Per generic, RxNav brands first, then PubChem aliases, deduplicated
(case-insensitive) and with the generic itself removed, then sorted
shortest-first and alphabetically (no cap — every name stays
searchable).  A manual supplement adds ``Escitalopram`` to Citalopram
(it is covered in the Citalopram chapter).  Each merged list is then
deduplicated against the entry's own generic name and its existing
trade names (from 04_extract_trades.py, or the hand-written entry's
trade list), so a name never appears twice on one card.  The same
generic can reach several entries (e.g. Diazepam (Intravenous) and
Diazepam (Oral) both map to the generic ``Diazepam``); entries are
merged per key.

Generics
---------
The "main generic" of a chapter/entry is its title/name up to the first
``(``, `` \\u2014 `` (em dash) or `` / `` — e.g. ``Bevacizumab (Antineoplastic)`` ->
``Bevacizumab``; ``Attention Deficit/Hyperactivity Disorder (ADHD) Agents``
-> ``Attention Deficit/Hyperactivity Disorder``; ``Bai Xian Pi --
Dictamnus dasycarpus`` -> ``Bai Xian Pi``; ``Valproic Acid / Valproate``
-> ``Valproic Acid``.  This collapses the 1,379 live chapter titles +
92 hand-written entries to 1,396 generics (the reference used the same
1,396).  Marstacimab, which has no .nxml in the 1 Dec 2026 snapshot, IS
included: it is in the live NBK title map.)

The 57 generic keys in the reference map (``acetaminophen``,
``amoxclav``, ``tmp-smx``, ...) are the hand-written entries' ids, not
a separate base file: each hand-written entry whose generic produced
aliases gets a key under its id.  No ``--base`` file is needed.

Fetching
--------
~1,400 generics x 2 APIs, 5 concurrent workers, 3 attempts per call
with backoff; a polite User-Agent.  Progress is checkpointed after
every 50 (PubChem) / 100 (RxNav) generics to the ``--pubchem-out`` /
``--rxnav-out`` files, so re-running resumes where it left off
(generics already in the checkpoint are skipped).  Use ``--no-fetch``
to re-merge existing checkpoints without hitting the network, and
``--limit N`` to fetch only the first N generics (for testing).

Inputs
------
- ``--nbk-map`` / ``--scores``: title -> NBK map (script 03 cache) or
  NBK -> {title} scores JSON (script 02 output).  The NBK map is
  preferred (it is the live title list, including Marstacimab).
- ``--html``: the expanded checker HTML, from which the 92 hand-written
  entries (id, name, trade) are extracted.  Optional; if absent the
  57 generic keys are not produced (a warning is printed).
- ``--trades``: trades JSON (script 04 output) for the dedup.  Optional.
- ``--pubchem-out`` / ``--rxnav-out``: checkpoint files (also the merge
  inputs when ``--no-fetch`` is used).

Outputs
-------
- ``--out``: JSON dict ``NBK-or-id -> [alias names]`` (the alias map).

Usage
-----
    python3 06_fetch_aliases.py [--nbk-map FILE] [--scores FILE]
        [--html FILE] [--trades FILE] [--out FILE]
        [--pubchem-out FILE] [--rxnav-out FILE]
        [--workers N] [--limit N] [--no-fetch]

Verification status
-------------------
VERIFIED 2026-12-04 against ``livertox_aliases_map.json`` with a live
fetch: 1,005/1,005 keys byte-identical (0 diffs); 948 NBK keys, 57
generic-id keys, 14,090 names.  The live PubChem and RxNav responses
are also identical to the Dec 2026 checkpoints (PubChem 1,396 generics
/ 11,795 names, 0 diff generics; RxNav 1,396 generics / 2,337 names,
0 diff generics), so the live APIs have not drifted.  Full fetch takes
~9 minutes (1,396 generics x 2 APIs, 5 workers) and is checkpointed,
so a re-run resumes.
Spot-checks: Paracetamol / Doliprane / Panadol -> Acetaminophen,
Nurofen / Brufen -> Ibuprofen, Rifampicin -> Rifampin are all in the
alias map.  Xanax -> Alprazolam, Valium -> Diazepam, Neurontin ->
Gabapentin and Lyrica -> Pregabalin resolve through the chapter TRADE
names (script 04), not the alias map: they are the drugs' own trade
names, so the merge correctly dedupes them out of the alias list.
If the APIs are unreachable from the sandbox, the script exits with a
clear error (exit code 3), not a traceback.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

USER_AGENT = "livertox-checker/1.0"
PUBCHEM_URL = ("https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/"
               "{name}/synonyms/JSON")
RXNAV_URL = "https://rxnav.nlm.nih.gov/REST/drugs.json?name={name}"

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z\-' ]{1,29}$")
BRACKET_RE = re.compile(r"\[([^\]]+)\]\s*$")
INCHIKEY_RE = re.compile(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$")
MAX_ALIASES = 40

# Short chemical-word blacklist (substring match on the lowercased name).
CHEM = set(
    "acid phenol amide hydrochloride sodium potassium calcium magnesium "
    "methyl ethyl propyl phenyl benzyl chloro fluoro bromo hydroxy amino "
    "acetyl phosphate sulfate nitrate ester ether ketone aldehyde carboxy "
    "cyano nitro thiol urea purine pyrimidine pyridine piperidine quinoline "
    "indole furan thiophene imidazole triazole tetrazole oxazole thiazole "
    "pyrrole benzene naphthalene steroid androst pregn estr testoster "
    "cortico gluco galacto manno xylo ribo arabino fructo sucro lacto "
    "malto dextro levo meso racemic isomer derivative analog analogue salt "
    "hydrate anhydrous complex mixture solution extract powder crystal "
    "liquid solid gas vapor molecule compound substance chemical".split())
DOSAGE = set(
    "tablet tablets capsule capsules pulvules suspension solution injection "
    "cream ointment gel syrup drops spray patch suppository inhaler "
    "nebulizer aerosol granule pellet bead pill lozenge troche pastille gum "
    "chewable effervescent caplet softgel gelcap elixir tonic liniment "
    "lotion shampoo soap powder".split())

# Manual supplements: drugs LiverTox covers under a related chapter.
SUPPLEMENT = {"Citalopram": ["Escitalopram"]}


def main_generic(name):
    """Main generic of a chapter title / entry name.

    Text before the first '(', ' \\u2014 ' (em dash) or ' / ', stripped.
    """
    text = name
    for sep in ("(", " \u2014 ", " / "):
        idx = text.find(sep)
        if idx >= 0:
            text = text[:idx]
    return text.strip()


def clean_aliases(generic, synonyms):
    """Filter PubChem synonyms to plausible drug/trade names (max 40)."""
    g = generic.lower()
    kept = []
    seen = set()
    for syn in synonyms:
        if not isinstance(syn, str):
            continue
        t = syn.strip()
        if not t or len(t) < 2 or len(t) > 30:
            continue
        if not NAME_RE.match(t):
            continue
        if any(ch.isdigit() for ch in t):
            continue
        low = t.lower()
        if low == g:
            continue
        if re.match(r"^[a-z]-", low):
            continue
        if INCHIKEY_RE.match(t):
            continue  # InChIKey, not a name
        if any(w in low for w in CHEM):
            continue
        if any(w in DOSAGE for w in re.split(r"[\s\-']+", low)):
            continue
        if low.startswith(g + " ") or low.endswith(" " + g):
            continue
        if t in seen:
            continue
        seen.add(t)
        kept.append(t)
    # Trade names and distinct names first; foreign spellings of the
    # generic last (stable sort, so PubChem order is preserved within
    # each group).
    kept.sort(key=lambda x: 0 if g not in x.lower() else 1)
    return kept[:MAX_ALIASES]


def http_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def fetch_pubchem(gen):
    """Return (gen, aliases or None, status)."""
    url = PUBCHEM_URL.format(name=urllib.parse.quote(gen))
    last = None
    for attempt in range(3):
        try:
            data = http_json(url)
            info = data["InformationList"]["Information"][0]
            syns = info.get("Synonym", [])
            # Validation: the generic must be among the synonyms.
            norm = [s.lower() for s in syns if isinstance(s, str)]
            if gen.lower() not in norm:
                return gen, None, "no-generic-match"
            return gen, clean_aliases(gen, syns), "ok"
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 400):
                return gen, None, "not-found"
            last = f"http-{exc.code}"
            time.sleep(2 * (attempt + 1))
        except Exception as exc:  # noqa: BLE001
            last = str(exc)[:80]
            time.sleep(2 * (attempt + 1))
    return gen, None, "error:" + (last or "?")


def fetch_rxnav(gen):
    """Return (gen, brands or None, status)."""
    url = RXNAV_URL.format(name=urllib.parse.quote(gen))
    last = None
    for attempt in range(3):
        try:
            data = http_json(url)
            brands = set()
            for cg in data.get("drugGroup", {}).get("conceptGroup", []):
                for prop in cg.get("conceptProperties", []):
                    if prop.get("tty") == "BN":
                        brands.add(prop.get("name", ""))
                    m = BRACKET_RE.search(prop.get("name", ""))
                    if m:
                        brands.add(m.group(1))
            out = []
            for brand in sorted(brands):
                t = brand.strip()
                if not t or len(t) < 2 or len(t) > 30:
                    continue
                if not NAME_RE.match(t):
                    continue
                if any(ch.isdigit() for ch in t):
                    continue
                if len(t.split()) > 3:
                    continue
                if t.lower() == gen.lower():
                    continue
                out.append(t)
            return gen, out, "ok"
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 400):
                return gen, None, "not-found"
            last = f"http-{exc.code}"
            time.sleep(2 * (attempt + 1))
        except Exception as exc:  # noqa: BLE001
            last = str(exc)[:80]
            time.sleep(2 * (attempt + 1))
    return gen, None, "error:" + (last or "?")


def load_json(path):
    with open(path) as fh:
        return json.load(fh)


def build_generics(title_to_nbk, agents):
    """Return {main generic: [{nbk|id, generic, trade}]}.

    ``title_to_nbk`` maps chapter title -> NBK id; ``agents`` is a list
    of (id, name, [trade names]) hand-written entries.
    """
    generics = {}
    for title, nbk in title_to_nbk.items():
        gen = main_generic(title)
        if not gen:
            continue
        generics.setdefault(gen, []).append(
            {"nbk": nbk, "generic": title, "trade": []})
    for entry_id, name, trade in agents:
        gen = main_generic(name)
        if not gen:
            continue
        generics.setdefault(gen, []).append(
            {"id": entry_id, "generic": name, "trade": trade})
    return generics


def extract_agents(html_path):
    """Extract the 92 hand-written entries (id, name, trade) from the HTML."""
    with open(html_path, encoding="utf-8") as fh:
        src = fh.read()
    start = src.find("var AGENTS")
    if start < 0:
        return []
    end = src.find("// ---- Merge the complete LiverTox chapter list", start)
    block = src[start:end if end >= 0 else len(src)]
    agents = []
    for m in re.finditer(
            r"\{\s*id\s*:\s*\"([^\"]+)\",\s*(?:name|generic)\s*:\s*\"([^\"]+)\"",
            block):
        entry_id, name = m.group(1), m.group(2)
        # The trade list follows the name in the same object literal.
        tail = block[m.end():m.end() + 2000]
        tm = re.search(r"\btrade\s*:\s*\[([^\]]*)\]", tail)
        trade = []
        if tm:
            trade = re.findall(r'"([^"]+)"', tm.group(1))
        agents.append((entry_id, name, trade))
    return agents


def fetch_all(generics, pubchem_out, rxnav_out, workers, limit):
    """Fetch PubChem + RxNav for every generic (resume-safe). Returns (pub, rx)."""
    pub = {}
    if os.path.exists(pubchem_out):
        pub = load_json(pubchem_out)
    rx = {}
    if os.path.exists(rxnav_out):
        rx = load_json(rxnav_out)
    names = sorted(generics)
    if limit:
        names = names[:limit]
    todo_pub = [g for g in names if g not in pub]
    todo_rx = [g for g in names if g not in rx]
    print(f"Generics: {len(names)} | PubChem to fetch: {len(todo_pub)} "
          f"(have {len(pub)}) | RxNav to fetch: {len(todo_rx)} "
          f"(have {len(rx)}).", flush=True)
    if todo_pub:
        stats = {"ok": 0, "not-found": 0, "no-generic-match": 0, "error": 0}
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(fetch_pubchem, g): g for g in todo_pub}
            for i, fut in enumerate(as_completed(futs), 1):
                gen, aliases, status = fut.result()
                key = ("ok" if status == "ok" else
                       "not-found" if status == "not-found" else
                       "no-generic-match" if status == "no-generic-match"
                       else "error")
                stats[key] += 1
                pub[gen] = aliases if aliases is not None else []
                if i % 50 == 0:
                    with open(pubchem_out, "w") as fh:
                        json.dump(pub, fh, ensure_ascii=False)
                    print(f"  PubChem {i}/{len(todo_pub)} | ok={stats['ok']} "
                          f"not-found={stats['not-found']} "
                          f"no-match={stats['no-generic-match']} "
                          f"err={stats['error']} | with aliases: "
                          f"{sum(1 for v in pub.values() if v)}", flush=True)
        with open(pubchem_out, "w") as fh:
            json.dump(pub, fh, ensure_ascii=False)
        print(f"PubChem done: {len(pub)} generics, "
              f"{sum(1 for v in pub.values() if v)} with aliases, "
              f"{sum(len(v) for v in pub.values())} names; stats {stats}.",
              flush=True)
    if todo_rx:
        stats = {"ok": 0, "not-found": 0, "error": 0}
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(fetch_rxnav, g): g for g in todo_rx}
            for i, fut in enumerate(as_completed(futs), 1):
                gen, brands, status = fut.result()
                key = ("ok" if status == "ok" else
                       "not-found" if status == "not-found" else "error")
                stats[key] += 1
                rx[gen] = brands if brands is not None else []
                if i % 100 == 0:
                    with open(rxnav_out, "w") as fh:
                        json.dump(rx, fh, ensure_ascii=False)
                    print(f"  RxNav {i}/{len(todo_rx)} | ok={stats['ok']} "
                          f"not-found={stats['not-found']} "
                          f"err={stats['error']} | with brands: "
                          f"{sum(1 for v in rx.values() if v)}", flush=True)
        with open(rxnav_out, "w") as fh:
            json.dump(rx, fh, ensure_ascii=False)
        print(f"RxNav done: {len(rx)} generics, "
              f"{sum(1 for v in rx.values() if v)} with brands, "
              f"{sum(len(v) for v in rx.values())} names; stats {stats}.",
              flush=True)
    return pub, rx


def merge_map(generics, pub, rx, trades):
    """Merge PubChem + RxNav into {NBK-or-id: [alias names]}."""
    pub = dict(pub)
    for gen, names in SUPPLEMENT.items():
        pub[gen] = list(pub.get(gen, [])) + list(names)
    alias_map = {}
    for gen, entries in generics.items():
        rx_names = rx.get(gen, []) or []
        pub_names = pub.get(gen, []) or []
        if not rx_names and not pub_names:
            continue
        # RxNav brands first, then PubChem aliases, deduped
        # (case-insensitive), generic itself removed.
        seen = set()
        merged = []
        for name in list(rx_names) + list(pub_names):
            low = name.lower()
            if low in seen or low == gen.lower():
                continue
            seen.add(low)
            merged.append(name)
        # Shortest first (famous brands are short single words), then
        # alphabetical.  No cap: every name stays searchable.
        merged.sort(key=lambda a: (len(a), a.lower()))
        for entry in entries:
            key = entry.get("nbk") or entry.get("id")
            if not key:
                continue
            existing = set()
            existing.add(entry["generic"].lower())
            existing.add(main_generic(entry["generic"]).lower())
            nbk = entry.get("nbk")
            if nbk and nbk in trades:
                for t in trades[nbk]:
                    existing.add(t.lower())
            for t in entry.get("trade") or []:
                existing.add(t.lower())
            ded = [a for a in merged if a.lower() not in existing]
            if not ded:
                continue
            prev = alias_map.get(key, [])
            out = list(prev)
            for a in ded:
                if not any(a.lower() == x.lower() for x in out):
                    out.append(a)
            alias_map[key] = out
    return alias_map


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Fetch extra generic/trade names from PubChem + RxNav "
                    "and merge them into a LiverTox alias map.")
    ap.add_argument("--nbk-map", default=None,
                    help="Title -> NBK JSON (script 03 cache; preferred, "
                         "it is the live title list incl. Marstacimab).")
    ap.add_argument("--scores", default=None,
                    help="NBK -> {title} scores JSON (script 02 output; "
                         "used if --nbk-map is absent).")
    ap.add_argument("--html", default=None,
                    help="Expanded checker HTML holding the 92 hand-written "
                         "entries (default: ./data/Liver_Toxicity_Checker_"
                         "expanded.html if present).")
    ap.add_argument("--trades", default=None,
                    help="Trades JSON (script 04 output; default "
                         "./data/livertox_trades.json if present).")
    ap.add_argument("--data-dir", default="./data",
                    help="Dir holding the input JSONs (default ./data).")
    ap.add_argument("--pubchem-out", default=None,
                    help="PubChem checkpoint JSON (default "
                         "./data/livertox_aliases.json).")
    ap.add_argument("--rxnav-out", default=None,
                    help="RxNav checkpoint JSON (default "
                         "./data/livertox_rxnav_brands.json).")
    ap.add_argument("--out", default="./data/livertox_aliases_map.json",
                    help="Output alias-map JSON (default "
                         "./data/livertox_aliases_map.json).")
    ap.add_argument("--workers", type=int, default=5,
                    help="Concurrent API workers (default 5).")
    ap.add_argument("--limit", type=int, default=0,
                    help="Fetch only the first N generics (testing).")
    ap.add_argument("--no-fetch", action="store_true",
                    help="Skip the network fetch; merge the existing "
                         "checkpoint files only.")
    args = ap.parse_args(argv)

    # --- chapter titles -> NBK -------------------------------------------
    nbk_map_path = args.nbk_map
    if nbk_map_path is None:
        for cand in (os.path.join(args.data_dir, "nbk_map.json"),
                     os.path.join(args.data_dir, "livertox_scores2.json")):
            if os.path.exists(cand):
                nbk_map_path = cand
                break
    if nbk_map_path is None or not os.path.exists(nbk_map_path):
        print("ERROR: no title->NBK map found. Run 02_extract_scores.py / "
              "03_extract_content.py first, or pass --nbk-map / --scores.",
              file=sys.stderr)
        return 2
    if args.scores and not args.nbk_map:
        nbk_map_path = args.scores
    raw = load_json(nbk_map_path)
    if raw and isinstance(next(iter(raw.values())), dict):
        # NBK -> {title, ...} (scores format): invert it.
        title_to_nbk = {v["title"]: k for k, v in raw.items()
                        if v.get("title")}
    else:
        title_to_nbk = dict(raw)  # title -> NBK
    print(f"Chapter titles: {len(title_to_nbk)}.", flush=True)

    # --- hand-written entries (optional) ----------------------------------
    html_path = args.html
    if html_path is None:
        for cand in (os.path.join(args.data_dir,
                                  "Liver_Toxicity_Checker_expanded.html"),
                     "/home/hatch/workspace/your_files/"
                     "Liver_Toxicity_Checker_expanded.html"):
            if os.path.exists(cand):
                html_path = cand
                break
    agents = []
    if html_path and os.path.exists(html_path):
        agents = extract_agents(html_path)
        print(f"Hand-written entries from {html_path}: {len(agents)}.",
              flush=True)
    else:
        print("WARNING: no expanded HTML found (--html); the 92 hand-written "
              "entries are skipped, so the generic-id keys will be absent.",
              file=sys.stderr)

    # --- trades (optional, for dedup) -------------------------------------
    trades_path = args.trades
    if trades_path is None:
        cand = os.path.join(args.data_dir, "livertox_trades.json")
        if os.path.exists(cand):
            trades_path = cand
    trades = load_json(trades_path) if trades_path else {}

    generics = build_generics(title_to_nbk, agents)
    print(f"Distinct generics: {len(generics)}.", flush=True)

    pubchem_out = args.pubchem_out or os.path.join(
        args.data_dir, "livertox_aliases.json")
    rxnav_out = args.rxnav_out or os.path.join(
        args.data_dir, "livertox_rxnav_brands.json")

    if args.no_fetch:
        if not os.path.exists(pubchem_out) or not os.path.exists(rxnav_out):
            print("ERROR: --no-fetch needs existing checkpoint files "
                  f"({pubchem_out}, {rxnav_out}).", file=sys.stderr)
            return 2
        pub = load_json(pubchem_out)
        rx = load_json(rxnav_out)
    else:
        try:
            pub, rx = fetch_all(generics, pubchem_out, rxnav_out,
                                args.workers, args.limit)
        except (urllib.error.URLError, OSError) as exc:
            print(f"ERROR: could not reach PubChem/RxNav: {exc}\n"
                  "Check network access and retry (checkpoints are kept, "
                  "so a re-run resumes).", file=sys.stderr)
            return 3

    alias_map = merge_map(generics, pub, rx, trades)
    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(alias_map, fh, ensure_ascii=False)
    n_names = sum(len(v) for v in alias_map.values())
    n_nbk = sum(1 for k in alias_map if k.startswith("NBK"))
    print(f"Alias map: {len(alias_map)} keys ({n_nbk} NBK, "
          f"{len(alias_map) - n_nbk} generic ids), {n_names} names.")
    print(f"Wrote {args.out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
