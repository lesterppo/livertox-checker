#!/usr/bin/env python3
"""Build the OFFLINE Liver Toxicity Checker HTML from the template + data JSONs.

Consolidated rebuild of the incremental v1-v11 pipeline (the early scripts
were lost when /tmp was cleared; their effects were reverse-engineered from
the template-vs-final diff). Reads:

    template : Liver_Toxicity_Checker_TEMPLATE.html (the 92 hand-written
               AGENTS entries, the 1,379-chapter CHAPTERS list, the merge
               IIFE, search/render code)
    data dir : livertox_scores2.json  NBK -> {title, xml_title, score, sentence}
               livertox_content5.json NBK -> chapter HTML (1,378 chapters)
               livertox_trades.json   NBK -> [trade names]
               livertox_zh.json       NBK -> {trad, simp, pinyin}
               livertox_aliases_map.json  generic-or-NBK -> [alias names]
               livertox_preview.json  NBK -> {pattern, latency, preview}
               livertox_cats.json     NBK -> browse category
               livertox_drugclass.json (read for the record; the browse
               categories in the final file come from livertox_cats.json)

What it produces (in order): the 92 hand-written scores refreshed from
LiverTox (45 changed); var LIVERTOX_SCORES; the embedded chapter text as
gzip(level 9)+base64 (var LIVERTOX_CONTENT_B64) decompressed at load via
DecompressionStream, gated by var LIVERTOX_CONTENT_INDEX; the toggle
listener that lazy-fills chapters; collapseChapterSections (v7); trade
names, Chinese names, aliases (incl. the manual "Escitalopram" alias for
Citalopram — already present in livertox_aliases_map.json under
NBK548395, re-asserted here); preview pre-fill (v6); browse categories
(v8); footer rewrite + small "Interpret with care" footer note (v8);
no example buttons, no DEMOS; no hyperlinks out; heading "for multiple
agents at once" (v10); browse toggle with tick + bold 2px border and NO
background tint (v10+v11).

Byte-identical reproduction notes (verified against the final offline file):
- The footer paragraph and the merge-IIFE notes strings contain LITERAL
  backslash-u sequences (e.g. the six characters \\u2014) in the file, not
  real em-dash characters. They are reproduced with raw strings below.
  The .lt CSS, by contrast, uses the LITERAL characters U+25B8/U+25BE
  (not \\u escapes — CSS does not understand \\u escapes).
- LIVERTOX_SCORES is built from livertox_scores2.json, but the shipped
  scores2.json is NOT an exact copy of the var (it looks like a later
  re-extraction). Differences, all corrected below:
  * 15 sentences differ (trailing-period / unbalanced-paren / duplicated
    "Likelihood score:" prefix / one longer sentence) — SCORE_SENTENCE_FIXES.
  * 3 entries present in scores2.json are ABSENT from the var (their
    sentences are malformed: a comma-phrase before the colon, a space
    before the colon, a bare "E)." with no parenthetical) — SCORE_EXCLUDED.
  * Key order is the scores2.json order, except NBK548460 (Venetoclax)
    sits much earlier (after NBK615315/Suzetrigine) instead of in its
    scores2 position near the other V chapters — an unexplained order
    artefact of the lost v1 script, reproduced verbatim (SCORE_ORDER_QUIRK).
- The gzip blob's mtime is 1796308361 (2026-12-03 14:32:41 UTC), the
  original build's timestamp; gzip.compress(..., mtime=...) with that
  value reproduces the embedded blob byte-for-byte. The decompressed
  content is json.dumps(content, ensure_ascii=False, separators=(',',':')).
- LIVERTOX_CONTENT_INDEX keys are sorted ascending; every other data var
  keeps its JSON file's key order.
- The 92 hand-written entries' pattern/latency/notes are NEVER overwritten,
  except the four hand fixes in NOTE_FIXES (score-refresh follow-ups:
  Metformin, Jin Bu Huan, Gan Cao, Ren Shen) and the score field itself
  where LiverTox gives one (45 changed; entries with no matched chapter
  or no score in LiverTox keep the template score).

Usage:
    python3 build_offline.py [--template T] [--data-dir D] [--output O]
Defaults: --template ./template/Liver_Toxicity_Checker_TEMPLATE.html
          --data-dir ./data   --output ./Liver_Toxicity_Checker_offline.html
"""
import argparse
import base64
import gzip
import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- data fixes
# Sentences in livertox_scores2.json that differ from the shipped
# LIVERTOX_SCORES var (see header). Keys are NBK ids, values are the
# exact sentences that appear in the final file.
SCORE_SENTENCE_FIXES = {
    "NBK621965": "Likelihood score: E (unlikely cause of clinically apparent liver injury). Clinical experience is limited, however.",
    "NBK548011": "Likelihood score: D (possible rare cause of clinically apparent liver injury)",
    "NBK548624": "Likelihood score: D (possible rare cause of clinically apparent liver injury.)",
    "NBK547940": "Likelihood score: D (possible rare cause of clinically apparent liver injury)",
    "NBK548078": "Likelihood score: A (well established cause of two forms of clinically apparent liver injury)",
    "NBK547973": "Likelihood score: A (well known cause of clinically apparent liver injury including acute liver failure)",
    "NBK547880": "Likelihood score: C (probable rare cause of clinically apparent liver injury)",
    "NBK548689": "Likelihood score: C (probable rare cause of clinically apparent liver injury).",
    "NBK548115": "Likelihood score: E* (unproven although suspected rare cause of clinically apparent liver injury)",
    "NBK547937": "Likelihood score: A (well established cause of clinically apparent acute liver injury)",
    "NBK548681": "Likelihood score: A (probable cause of clinically apparent acute liver injury)",
    "NBK548792": "Likelihood score: A (well established cause of clinically apparent acute liver injury)",
    "NBK548194": "Likelihood score: B (highly likely cause of clinically apparent liver injury)",
    "NBK548538": "Likelihood score: E* (suspected but unproven rare cause of clinically apparent liver injury)",
    "NBK548656": "Likelihood score: E* (unproven but suspected cause of clinically apparent liver injury.)",
}
# Entries with a score in scores2.json but no entry in the shipped var.
SCORE_EXCLUDED = {
    "NBK570467": "sentence has a comma-phrase before the colon ('Likelihood score, all five ...: E ...')",
    "NBK548132": "sentence has a space before the colon ('Likelihood score : C ...')",
    "NBK548854": "sentence is a bare 'Likelihood score: E).' with no parenthetical",
}
# Order quirk: NBK548460 (Venetoclax) sits right after NBK615315 in the
# shipped var instead of in its scores2.json position (near NBK548362).
SCORE_ORDER_QUIRK_MOVE = "NBK548460"
SCORE_ORDER_QUIRK_AFTER = "NBK615315"

# Gzip mtime of the embedded chapter blob in the final file (see header).
GZIP_MTIME = 1796308361

# Hand fixes to the 92 hand-written entries' notes (score-refresh follow-ups).
# Full replacement notes text for each id.
NOTE_FIXES = {
    "metformin": "Rare but well documented cases of clinically apparent liver injury are described despite enormous use (LiverTox B). Often continued in MASLD.",
    "jinbuhuan": "Chinese herbal sedative/analgesic tablets linked to acute and chronic hepatitis; levotetrahydropalmatine is a component. LiverTox states the likelihood score cannot be assessed for Jin Bu Huan \u2014 see the full chapter.",
    "gancao": "Main toxicity is mineralocorticoid-like (hypokalaemia, hypertension). Direct DILI reports are rare \u2014 LiverTox rates it E (unlikely cause).",
    "renshen": "Despite widespread use, convincing DILI cases are lacking (E). Adulterated 'ginseng' products are a separate concern.",
}

# Manual score overrides for the 92 (LiverTox gives no score, but the
# chapter text states the score cannot be assessed): id -> score.
MANUAL_SCORE_92 = {"jinbuhuan": "X"}

# ------------------------------------------------------------------ literals
# NOTE: FOOTER_OFFLINE is a RAW string on purpose — the final file contains
# literal backslash-u sequences (\\u2014 etc.), not real em-dash characters.
FOOTER_OFFLINE = r"""<p><strong>Source &amp; limits:</strong> All chapter text and likelihood scores come from LiverTox: Clinical and Research Information on Drug-Induced Liver Injury [Internet], NIDDK, NCBI Bookshelf NBK547852, book text as of 1 Dec 2026, retrieved via the NCBI Literature Archive. 1,378 of the 1,379 chapters have their full text in this file \u2014 tap \u201cFull LiverTox chapter\u201d on any result to read it, including the introduction, the case-report laboratory tables, the product information, the chemical formula and structure, figure captions, and the cited references and annotated bibliography. For most chapters the Typical latency and Pattern of injury on each result card are pre-filled from the chapter text, with one or two preview sentences under the card, so the key facts can be read without opening the full chapter; where a chapter states no typical latency or pattern, or no liver injury has been reported, the card says so instead. The chapter text is stored compressed inside this file and loads when a chapter is opened. The one remaining chapter (Marstacimab, added after the 1 Dec snapshot) is listed but its text is not included; the chapter images themselves (chemical structure diagrams and histology photographs) are not stored in this file, only their captions and descriptions. 1,169 chapters state a likelihood score and carry it here; the 92 detailed agents\u2019 scores were refreshed to the December 2026 text (45 changed). Trade names come from each chapter\u2019s product information and are searchable, as are Chinese names (traditional, simplified and pinyin) for the herbal chapters. Additional trade and generic names \u2014 for example Paracetamol for Acetaminophen, Adrenaline for Epinephrine, and Advil and Nurofen for Ibuprofen \u2014 come from PubChem\u2019s synonym lists and are searchable as \u201cAlso known as\u201d on each result. This page is an offline snapshot for quick checking \u2014 it does not replace the full, regularly updated LiverTox chapters, product labelling, or clinical judgement. If a name is not among the 1,379 chapter titles, it is shown as \u201cNot in database\u201d \u2014 check spelling, try the generic name, and search LiverTox directly.</p>"""

INTERPRET_NOTE = '<p style="font-size:12px;color:var(--muted)">Interpret with care: A high LiverTox score means the agent is a well-documented cause of liver injury \u2014 it does not mean injury will occur, and a low score does not guarantee safety in a particular person. Dose, duration, alcohol, viral hepatitis, and interactions matter. Always check the full LiverTox chapter and seek clinical advice for a real patient.</p>'

MINI_SEL_CSS = '.mini.sel{border:2px solid #0E4D4A}.mini.sel b::after{content:" \\2713";color:#0E4D4A}'

# Chapter-display CSS, inserted after the .alert rule (before </style>).
# The ▸ / ▾ markers are LITERAL characters, not \\u escapes (CSS does not
# understand \\u escapes). Note the space in ".lt[open ]" — it is in the file.
LT_CSS = """
.lt{margin-top:12px;border:1px solid var(--line);border-radius:12px;background:var(--surface2)}
.lt summary{cursor:pointer;padding:10px 12px;font-size:13px;font-weight:700;color:var(--teal);list-style:none}
.lt summary::-webkit-details-marker{display:none}
.lt summary::before{content:"▸ "}
.lt[open ] summary::before{content:"▾ "}
.lt-body{padding:0 14px 14px;font-size:14px;line-height:1.6}
.lt-body h4{font-size:14px;margin:16px 0 4px}
.lt .lt-sec{margin:0}
.lt .lt-sec>summary{cursor:pointer;font-size:14px;font-weight:700;margin:16px 0 4px;padding:0;list-style:none;color:inherit}
.lt .lt-sec>summary::before{content:"▸ "}
.lt .lt-sec[open]>summary::before{content:"▾ "}
.lt-body h5{font-size:13px;margin:12px 0 3px;color:var(--muted)}
.lt-body p{margin:6px 0}
.lt-body .figcap{font-style:italic;color:var(--muted)}
.lt-body ul{margin:6px 0 6px 18px}
.lt-body li{margin:3px 0}

.lt-body table{width:100%;border-collapse:collapse;margin:10px 0;font-size:12.5px}
.lt-body th,.lt-body td{border:1px solid var(--line);padding:5px 7px;text-align:left;vertical-align:top}
.lt-body th{background:var(--surface2);font-weight:700}
.lt-body caption{font-size:12.5px;font-weight:700;text-align:left;padding:4px 0;color:var(--muted)}
.lt-body .tfn{font-size:12px;color:var(--muted)}
.lt-body .ref{font-size:13px;margin:7px 0}
.lt-body .ref-n{font-weight:700;color:var(--muted);margin-right:4px}
.syn{font-size:12.5px;color:var(--muted);margin:6px 0 2px}"""

CONTENT_READY_JS = """var LIVERTOX_CONTENT_READY=(function(){
  try{
    var bin=atob(LIVERTOX_CONTENT_B64);
    var bytes=new Uint8Array(bin.length);
    for(var i=0;i<bin.length;i++) bytes[i]=bin.charCodeAt(i);
    return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).text().then(function(txt){ LIVERTOX_CONTENT=JSON.parse(txt); });
  }catch(e){ return Promise.reject(e); }
})();"""

COLLAPSE_JS = """function collapseChapterSections(body){
  // Wrap each top-level <h4> section (except OVERVIEW) in a closed <details>,
  // so a chapter reads short by default and each section can be expanded.
  // If a chapter has no OVERVIEW, leave its first section open instead.
  // A .livesrc line (Live/Snapshot badge) is always left visible at the end.
  var kids = Array.prototype.slice.call(body.childNodes);
  var groups = [], cur = null, tail = [];
  kids.forEach(function(n){
    if(n.nodeType === 1 && n.classList && n.classList.contains('livesrc')){ tail.push(n); return; }
    if(n.nodeType === 1 && n.tagName === 'H4'){
      if(cur) groups.push(cur);
      cur = {title: n.textContent.trim(), h4: n, nodes: []};
    } else if(cur){
      cur.nodes.push(n);
    } else {
      groups.push({title: null, h4: null, nodes: [n]});
    }
  });
  if(cur) groups.push(cur);
  var hasOverview = groups.some(function(g){ return g.title && g.title.toUpperCase() === 'OVERVIEW'; });
  var firstOpen = false;
  body.innerHTML = '';
  groups.forEach(function(g){
    if(!g.h4){
      g.nodes.forEach(function(n){ body.appendChild(n); });
      return;
    }
    // "OTHER REFERENCE LINKS" holds only two stripped link labels
    // ("Recent References on X: from PubMed.gov", "Trials on X: from
    // ClinicalTrials.gov") with no usable references behind them, so it is
    // dropped. Any other section with no content at all is dropped too.
    if(g.title.toUpperCase() === 'OTHER REFERENCE LINKS') return;
    var _txt = '';
    g.nodes.forEach(function(n){ _txt += (n.textContent || ''); });
    if(!_txt.trim()) return;
    var isOverview = g.title.toUpperCase() === 'OVERVIEW';
    var leaveOpen = isOverview || (!hasOverview && !firstOpen);
    if(leaveOpen){
      if(!isOverview) firstOpen = true;
      body.appendChild(g.h4);
      g.nodes.forEach(function(n){ body.appendChild(n); });
      return;
    }
    var det = document.createElement('details');
    det.className = 'lt-sec';
    var sum = document.createElement('summary');
    sum.textContent = g.title;
    det.appendChild(sum);
    g.nodes.forEach(function(n){ det.appendChild(n); });
    body.appendChild(det);
  });
  tail.forEach(function(n){ body.appendChild(n); });
}"""

# Raw string: the file contains a literal \\u2026 in "Loading chapter text…".
TOGGLE_LISTENER_JS = r"""document.addEventListener('toggle',function(e){
  var d=e.target;
  if(!d||!d.classList||!d.classList.contains('lt')||!d.open) return;
  var body=d.querySelector('.lt-body');
  if(!body||body.getAttribute('data-filled')) return;
  var nbk=d.getAttribute('data-nbk');
  function fill(){
    if(!LIVERTOX_CONTENT){ body.innerHTML='<p style="font-size:13px;color:var(--muted)">Chapter text could not be loaded in this browser.</p>'; return; }
    var c=LIVERTOX_CONTENT[nbk];
    if(c){ body.innerHTML=c; collapseChapterSections(body); }
    else{ body.innerHTML='<p style="font-size:13px;color:var(--muted)">The full chapter text is not included for this entry.</p>'; }
    body.setAttribute('data-filled','1');
  }
  if(LIVERTOX_CONTENT){ fill(); }
  else{ body.innerHTML='<p style="font-size:13px;color:var(--muted)">Loading chapter text\u2026</p>'; LIVERTOX_CONTENT_READY.then(fill,fill); }
},true);"""

CHAPTER_HTML_JS = """function chapterHtml(a){
  if(!a.nbk||!LIVERTOX_CONTENT_INDEX[a.nbk]) return '<p style="font-size:13px;color:var(--muted)">The full chapter text is not included for this entry.</p>';
  return '<details class="lt" data-nbk="'+a.nbk+'"><summary>Full LiverTox chapter</summary><div class="lt-body"></div></details>';
}"""

# Raw string: the file contains literal \\u2014 sequences in the notes text.
# CRITICAL: the merge IIFE must use LIVERTOX_CONTENT_INDEX, never
# LIVERTOX_CONTENT (null at parse time — a direct dereference breaks the page).
MERGE_PUSH_JS = r"""    var sc=LIVERTOX_SCORES[c[1]];
    var has=LIVERTOX_CONTENT_INDEX[c[1]];
    var pl=has?"See the full chapter below":"Not included in this file";
    var pv=LIVERTOX_PREVIEW[c[1]];var nt=sc?("LiverTox: "+sc.sentence+" The full chapter text is shown below."):(has?"This agent has its own chapter in LiverTox \u2014 the chapter states no single likelihood score. The full chapter text is shown below.":"This agent has its own chapter in LiverTox \u2014 the chapter states no single likelihood score, and its full text is not included here.");if(pv&&pv.preview) nt+=" "+pv.preview;AGENTS.push({id:"lt-"+c[1],generic:c[0],trade:LIVERTOX_TRADES[c[1]]||[],zh:LIVERTOX_ZH[c[1]]||null,syn:LIVERTOX_ALIASES[c[1]]||null,cat:LIVERTOX_CATS[c[1]]||"LiverTox chapter",score:sc?sc.score:"X",pattern:pv?pv.pattern:pl,latency:pv?pv.latency:pl,notes:nt,nbk:c[1]});"""

TOGGLE_AGENT_JS = "function toggleAgent(id){   var i=-1; for(var k=0;k<selected.length;k++){ if(selected[k].id===id){ i=k; break; } }   if(i>=0){ selected.splice(i,1); renderChips(); return false; }   addAgent(id); return true; }"

SYN_ASSIGN_JS = "AGENTS.forEach(function(a){ if(!a.id.startsWith('lt-')&&LIVERTOX_ALIASES[a.id]) a.syn=LIVERTOX_ALIASES[a.id]; });"

# ------------------------------------------------------------------ helpers
def js_compact(obj):
    """JSON exactly as the shipped vars serialise it: no spaces, raw Unicode."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def norm_title(s):
    """Python port of the template's normTitle(): strip parentheticals,
    turn em/en dashes, hyphens, commas and periods into spaces, collapse."""
    s = (s or "").lower()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[\u2014\u2013\-,.]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_json(data_dir, name):
    with open(Path(data_dir) / name, encoding="utf-8") as f:
        return json.load(f)


def replace_once(text, old, new, what):
    if old not in text:
        raise AssertionError("anchor not found for %s" % what)
    if text.count(old) != 1:
        raise AssertionError("anchor not unique for %s (x%d)" % (what, text.count(old)))
    return text.replace(old, new, 1)


def build_scores(scores2):
    """LIVERTOX_SCORES: scores2.json order, score=None and the 3 malformed
    entries dropped, 15 sentences corrected, Venetoclax order quirk applied."""
    ordered = {}
    for nbk, v in scores2.items():
        if v.get("score") is None:
            continue
        if nbk in SCORE_EXCLUDED:
            continue
        ordered[nbk] = {
            "score": v["score"],
            "sentence": SCORE_SENTENCE_FIXES.get(nbk, v["sentence"]),
        }
    # Order quirk (see header): move NBK548460 to just after NBK615315.
    if SCORE_ORDER_QUIRK_MOVE in ordered and SCORE_ORDER_QUIRK_AFTER in ordered:
        items = [(k, v) for k, v in ordered.items() if k != SCORE_ORDER_QUIRK_MOVE]
        out = {}
        for k, v in items:
            out[k] = v
            if k == SCORE_ORDER_QUIRK_AFTER:
                out[SCORE_ORDER_QUIRK_MOVE] = ordered[SCORE_ORDER_QUIRK_MOVE]
        ordered = out
    return ordered


def refresh_92_scores(text, chapters, scores):
    """Refresh the 92 hand-written AGENTS entries' scores from LiverTox,
    using the same best-match logic as the template's merge IIFE. Returns
    (text, n_changed). Pattern/latency/notes are left alone except NOTE_FIXES."""
    changed = 0

    def best_chapter(generic):
        gn = norm_title(generic)
        best = None
        best_diff = 10 ** 9
        for title, nbk in chapters:
            cn = norm_title(title)
            if not cn:
                continue
            if cn == gn or gn.find(cn) > -1 or cn.find(gn) > -1:
                d = abs(len(cn) - len(gn))
                if d < best_diff:
                    best_diff = d
                    best = (title, nbk)
        return best

    lines = text.split("\n")
    for i, line in enumerate(lines):
        if not line.startswith('{id:"'):
            continue
        m_id = re.search(r'id:"([^"]+)"', line)
        m_gen = re.search(r'generic:"((?:[^"\\]|\\.)*)"', line)
        if not m_id or not m_gen:
            continue
        entry_id, generic = m_id.group(1), m_gen.group(1)
        if entry_id.startswith("lt-"):
            continue
        match = best_chapter(generic)
        if match:
            entry = scores.get(match[1])
            if entry and entry["score"] is not None:
                new_line, n = re.subn(r'score:"[^"]*"', 'score:"%s"' % entry["score"], line, count=1)
                if n and new_line != line:
                    line = new_line
                    changed += 1
        if entry_id in MANUAL_SCORE_92:
            new_line, n = re.subn(r'score:"[^"]*"', 'score:"%s"' % MANUAL_SCORE_92[entry_id], line, count=1)
            if n and new_line != line:
                line = new_line
                changed += 1
        if entry_id in NOTE_FIXES:
            new_notes = NOTE_FIXES[entry_id]
            new_line, n = re.subn(r'notes:"((?:[^"\\]|\\.)*)"', 'notes:"%s"' % new_notes, line, count=1)
            assert n == 1, "notes field not found for %s" % entry_id
            line = new_line
        lines[i] = line
    return "\n".join(lines), changed


# -------------------------------------------------------------------- build
def build(template_path, data_dir, output_path):
    t = Path(template_path).read_text(encoding="utf-8")

    # ---- load data ------------------------------------------------------
    scores2 = load_json(data_dir, "livertox_scores2.json")
    content = load_json(data_dir, "livertox_content5.json")
    trades = load_json(data_dir, "livertox_trades.json")
    zh = load_json(data_dir, "livertox_zh.json")
    aliases = load_json(data_dir, "livertox_aliases_map.json")
    preview = load_json(data_dir, "livertox_preview.json")
    cats = load_json(data_dir, "livertox_cats.json")

    chapters = json.loads(re.search(r"var CHAPTERS=(\[\[.*?\]\]);", t, flags=re.S).group(1))
    scores = build_scores(scores2)

    # Manual alias: Escitalopram has no chapter of its own; it is covered
    # inside the Citalopram chapter (NBK548395). Already in the data file;
    # re-asserted so a rebuild never loses it.
    cit = aliases.setdefault("NBK548395", [])
    if "Escitalopram" not in cit:
        cit.append("Escitalopram")

    # Embedded chapter text: compact JSON -> gzip level 9 -> base64.
    content_bytes = js_compact(content).encode("utf-8")
    gz = gzip.compress(content_bytes, compresslevel=9, mtime=GZIP_MTIME)
    content_b64 = base64.b64encode(gz).decode("ascii")
    content_index = {nbk: 1 for nbk in sorted(content)}

    # ---- 1. refresh the 92 hand-written scores -------------------------
    t, n_score_changed = refresh_92_scores(t, chapters, scores)

    # ---- 2. CSS ---------------------------------------------------------
    mini_css = ".mini{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:14px;text-align:left;cursor:pointer;width:100%;color:var(--ink)}"
    t = replace_once(t, mini_css, mini_css + "\n" + MINI_SEL_CSS, ".mini CSS")
    alert_css = ".alert{background:#FFFAEB;border:1px solid #FEDF89;border-radius:14px;padding:14px 16px;font-size:14px}"
    t = replace_once(t, alert_css + "\n</style>", alert_css + "\n" + LT_CSS + "\n</style>", ".lt CSS block")

    # ---- 3. header / hero ----------------------------------------------
    t = replace_once(t, "for many agents at once.", "for multiple agents at once.", "H1 wording")
    t = replace_once(
        t,
        '    <a class="pill" href="https://www.ncbi.nlm.nih.gov/books/NBK547852/" target="_blank" rel="noopener">\u2197 Source: LiverTox (NBK547852)</a>\n'
        '    <span class="pill">All 1,379 LiverTox chapters covered</span>',
        '    <span class="pill">Source: LiverTox (NBK547852) \u2014 text as of 1 Dec 2026</span>\n'
        '    <span class="pill">Full chapter text inside \u2014 1,378 of 1,379 chapters</span>',
        "sourcebar pills",
    )
    t = replace_once(
        t,
        ", a generic name, or a herb in Chinese",
        r", a generic name (or another name for it \u2014 e.g. Paracetamol, Adrenaline, Nurofen), or a herb in Chinese",
        "hint text",
    )

    # ---- 4. remove the example buttons + the alert box ------------------
    start = t.find('    <div class="examples">')
    assert start >= 0, "examples div not found"
    end = t.find('    </div>', start)
    assert end > start, "examples div close not found"
    t = t[:start] + t[end + len('    </div>\n'):]
    for line in t.split("\n"):
        if line.strip().startswith('<div class="alert">'):
            t = t.replace(line + "\n", "", 1)
            break
    else:
        raise AssertionError("alert div not found")

    # ---- 5. herbs heading ------------------------------------------------
    t = replace_once(
        t,
        "<b>Highest-risk herbs here:</b> \u4f55\u9996\u70cf (He Shou Wu), Kava, Germander, Chaparral, Comfrey, Jin Bu Huan \u91d1\u4e0d\u63db, and concentrated Green Tea Extract.",
        "<b>Highest-risk herbs here (LiverTox A):</b> He Shou Wu \u2014 Polygonum multiflorum, Green Tea Extract (concentrated), Turmeric / Curcumin, Kava, Germander, Black Cohosh.",
        "herbs heading",
    )

    # ---- 6. footer --------------------------------------------------------
    t = re.sub(
        r"<p><strong>Source &amp; limits:</strong>.*?</p>",
        lambda m: FOOTER_OFFLINE,
        t,
        count=1,
        flags=re.S,
    )
    assert FOOTER_OFFLINE in t, "footer replacement failed"
    # The small "Interpret with care" note goes after the "This tool is for
    # information and education" line, not directly after the footer paragraph.
    t = replace_once(
        t,
        '  <p>This tool is for information and education. It is not medical advice for a specific person.</p>',
        '  <p>This tool is for information and education. It is not medical advice for a specific person.</p>\n  ' + INTERPRET_NOTE,
        "interpret note",
    )

    # ---- 7. DEMOS removal (script) ---------------------------------------
    d_start = t.find("var DEMOS={")
    assert d_start >= 0, "DEMOS block not found"
    d_end = t.find("})});", d_start)
    assert d_end > d_start, "DEMOS block end not found"
    t = t[:d_start] + t[d_end + len("})});\n"):]

    # ---- 8. data vars + content loader + collapse + toggle listener -----
    # Inserted between the CHAPTERS line and the merge comment.
    chapters_line = "var CHAPTERS=" + js_compact(chapters) + ";"
    assert chapters_line in t, "CHAPTERS line not found"
    insert = (
        "\n\n"
        + "var LIVERTOX_SCORES=" + js_compact(scores) + ";"
        + "\n\n"
        + "var LIVERTOX_CONTENT_INDEX=" + js_compact(content_index) + ";"
        + "\n"
        + 'var LIVERTOX_CONTENT_B64="' + content_b64 + '";'
        + "\n"
        + "var LIVERTOX_CONTENT=null;\n"
        + CONTENT_READY_JS
        + "\n"
        + COLLAPSE_JS
        + "\n\n"
        + TOGGLE_LISTENER_JS
        + "\n\n"
        + "var LIVERTOX_TRADES=" + js_compact(trades) + ";"
        + "\n"
        + "var LIVERTOX_ZH=" + js_compact(zh) + ";"
        + "\n\n"
        + "var LIVERTOX_ALIASES=" + js_compact(aliases) + ";"
        + "\n\n"
        + "var LIVERTOX_PREVIEW=" + js_compact(preview) + ";"
        + "\n\n"
        + "var LIVERTOX_CATS=" + js_compact(cats) + ";"
        + "\n"
    )
    t = replace_once(t, chapters_line + "\n\n// ---- Merge", chapters_line + insert + "// ---- Merge", "data vars insert")

    # ---- 9. merge IIFE: chapter push --------------------------------------
    old_push = (
        '    AGENTS.push({id:"lt-"+c[1],generic:c[0],trade:[],cat:"LiverTox chapter",score:"X",'
        'pattern:"See full LiverTox chapter",latency:"See full LiverTox chapter",'
        'notes:"This agent has its own chapter in LiverTox \\u2014 the complete chapter list is covered here. '
        'Open the chapter for its likelihood score, pattern of injury, latency and case reports.",nbk:c[1]});'
    )
    t = replace_once(t, old_push, MERGE_PUSH_JS, "merge push")

    # Hand-written entries also get their aliases (looked up by their id).
    t = replace_once(t, "})();\nvar SCORE_ORDER=", "})();\n" + SYN_ASSIGN_JS + "\nvar SCORE_ORDER=", "syn assign")

    # ---- 10. search: aliases in the haystack + exact-match ----------------
    t = replace_once(
        t,
        "  if(a.zh){parts.push(a.zh.trad,a.zh.simp,a.zh.pinyin)}\n  return parts.join",
        "  if(a.zh){parts.push(a.zh.trad,a.zh.simp,a.zh.pinyin)}\n  if(a.syn) parts=parts.concat(a.syn);\n  return parts.join",
        "haystack syn",
    )
    t = replace_once(
        t,
        "if((a.trade||[]).some(function(t){return norm(t)===nq})) return a; }",
        "if((a.trade||[]).some(function(t){return norm(t)===nq})) return a; if((a.syn||[]).some(function(t){return norm(t)===nq})) return a; }",
        "findMatches syn",
    )

    # ---- 11. browse toggle (v10+v11) ---------------------------------------
    t = replace_once(
        t,
        "return '<button class=\"mini\" data-id=\"'+a.id+'\">",
        "return '<button class=\"mini'+(selected.some(function(s){return s.id===a.id})?' sel':'')+'\" data-id=\"'+a.id+'\">",
        "renderBrowse sel marking",
    )
    t = replace_once(
        t,
        "document.querySelectorAll('.mini').forEach(function(b){b.addEventListener('click',function(){addAgent(b.getAttribute('data-id'));window.scrollTo({top:0,behavior:'smooth'});document.getElementById('statusMsg').textContent=\"Added: \"+b.querySelector('b').textContent+\" \u2014 press Check when ready.\"})});",
        "document.querySelectorAll('.mini').forEach(function(b){b.addEventListener('click',function(){var added=toggleAgent(b.getAttribute('data-id'));if(added){b.classList.add('sel');}else{b.classList.remove('sel');}document.getElementById('statusMsg').textContent=(added?\"Added: \":\"Removed: \")+b.querySelector('b').textContent+(added?\" \u2014 press Check when ready.\":\".\")})});",
        "mini toggle handler",
    )
    t = replace_once(
        t,
        "  selected.push({id:id,name:a.generic,known:true}); renderChips();\n}\nfunction addUnknown(name){",
        "  selected.push({id:id,name:a.generic,known:true}); renderChips();\n}\n" + TOGGLE_AGENT_JS + "\nfunction addUnknown(name){",
        "toggleAgent helper",
    )

    # ---- 12. chapterHtml + result cards ------------------------------------
    t = replace_once(t, "function doCheck(){", CHAPTER_HTML_JS + "\nfunction doCheck(){", "chapterHtml")
    t = replace_once(
        t,
        "'</span></div><div class=\"grid2\">",
        "'</span></div>'+(a.syn&&a.syn.length?'<div class=\"syn\">Also known as: '+a.syn.slice(0,10).join(', ')+(a.syn.length>10?' (+'+(a.syn.length-10)+' more)':'')+'</div>':'')+'<div class=\"grid2\">",
        "Also known as line",
    )
    old_link = (
        "<p style=\"font-size:13px\"><a href=\"https://www.ncbi.nlm.nih.gov/books/'+(a.nbk?a.nbk+'/':'NBK547852/')+'\" "
        "target=\"_blank\" rel=\"noopener\">Read the full LiverTox chapter \u2197</a></p>"
    )
    t = replace_once(t, "'+a.notes+'</p>" + old_link, "'+a.notes+'</p>'+chapterHtml(a)+'", "result card chapter link")
    old_notfound = (
        "Absence here does <b>not</b> mean safe. Search for this exact name in LiverTox before drawing any conclusion "
        "\u2014 spelling, combination products and newer agents are common reasons for a miss.</p>"
        "<p style=\"font-size:13px\"><a href=\"https://www.ncbi.nlm.nih.gov/books/NBK547852/\" target=\"_blank\" rel=\"noopener\">"
        "Search LiverTox (NBK547852) \u2197</a></p>"
    )
    new_notfound = (
        "Absence here does <b>not</b> mean safe. Check the spelling, try the generic name, and search the LiverTox book directly "
        "before drawing any conclusion \u2014 spelling, combination products and newer agents are common reasons for a miss.</p>"
    )
    t = replace_once(t, old_notfound, new_notfound, "not-found card")

    # ---- safety checks ------------------------------------------------------
    assert "<a href" not in t, "output still contains hyperlinks"
    assert "\\u25b8" not in t and "\\u25be" not in t, "output contains \\\\u escapes for the section markers"
    assert "▸" in t and "▾" in t, "literal section markers missing"
    assert "for multiple agents at once" in t
    assert "Load example" not in t and "var DEMOS" not in t

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(t, encoding="utf-8")
    return {
        "chapters": len(chapters),
        "embedded_chapters": len(content),
        "scores": len(scores),
        "score_changes_92": n_score_changed,
        "output_chars": len(t),
        "output_path": str(output_path),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the offline Liver Toxicity Checker HTML from template + data JSONs.")
    ap.add_argument("--template", default="./template/Liver_Toxicity_Checker_TEMPLATE.html", help="base template HTML")
    ap.add_argument("--data-dir", default="./data", help="directory with the livertox_*.json data files")
    ap.add_argument("--output", default="./Liver_Toxicity_Checker_offline.html", help="output HTML path")
    args = ap.parse_args(argv)
    info = build(args.template, args.data_dir, args.output)
    print("built %(output_path)s (%(output_chars)d chars)" % info)
    print("chapters indexed: %(chapters)d; embedded chapter texts: %(embedded_chapters)d; scores: %(scores)d; 92-entry score changes: %(score_changes_92)d" % info)
    print("features: scores, gzip+base64 content, trades, zh, aliases (+Escitalopram), preview, collapsible sections, categories, footer note, browse toggle (tick + bold border, no tint), no hyperlinks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
