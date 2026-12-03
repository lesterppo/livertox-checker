#!/usr/bin/env python3
"""Build the LIVE Liver Toxicity Checker HTML from the offline HTML + live_module.js.

The LIVE version is the offline file plus a live-fetch layer: when a chapter
is opened it first tries to fetch the current chapter text from LiverTox
(NCBI Books), shows the embedded 1 Dec 2026 snapshot instantly while it
waits, and swaps in the live text when it arrives.

Steps (all anchored so they survive small offline-file changes):
1. Insert the `.livesrc` CSS rule (the Live/Snapshot badge line under a
   chapter) after the `.lt-body .figcap` rule.
2. Add a LIVE badge to the H1 and replace the two sourcebar pills with
   live wording plus a `#liveStatus` pill (the book-version check in the
   live module fills it in).
3. Update the footer for the live version with SENTENCE-level replacements
   (not a wholesale footer rewrite) — IMPORTANT LESSON: the v6 footer
   pre-fill sentence ("For most chapters the Typical latency and Pattern
   of injury on each result card are pre-filled ...") must survive; it is
   asserted present afterwards. If the offline footer text ever changes,
   these replacements fail loudly instead of silently dropping that sentence.
4. Make chapterHtml render <details> whenever an nbk exists, even with no
   embedded content, so Marstacimab (no snapshot) can still be fetched live.
5. Replace the offline toggle listener with the live-first version from
   live_module.js. The listener is found by a BOUNDARY REGEX (from
   "document.addEventListener('toggle'" to the closing "},true);"), NOT a
   verbatim match — the verbatim match broke before when the offline
   listener changed. The live module itself is inserted immediately before
   the new listener.

Usage:
    python3 build_live.py [--input OFFLINE] [--module live_module.js] [--output LIVE]
Defaults: --input ./Liver_Toxicity_Checker_offline.html
          --module ./live_module.js
          --output ./Liver_Toxicity_Checker_LIVE.html
"""
import argparse
import re
import sys
from pathlib import Path

MODULE_MARKER = "// ==== LIVE MODULE ===="
LISTENER_MARKER = "// ==== LIVE TOGGLE LISTENER (replaces the offline toggle listener) ===="

LIVESRC_CSS = ".livesrc{font-size:12px;color:var(--muted);border-top:1px solid var(--line);padding-top:8px;margin-top:14px}"
LIVESRC_ANCHOR = ".lt-body .figcap{font-style:italic;color:var(--muted)}"

H1_OLD = "for multiple agents at once.</h1>"
H1_NEW = ('for multiple agents at once. <span style="font-size:16px;vertical-align:middle;'
          'background:var(--accent);color:#fff;border-radius:999px;padding:2px 10px">LIVE</span></h1>')

PILLS_OLD = (
    '    <span class="pill">Source: LiverTox (NBK547852) \u2014 text as of 1 Dec 2026</span>\n'
    '    <span class="pill">Full chapter text inside \u2014 1,378 of 1,379 chapters</span>'
)
PILLS_NEW = (
    '    <span class="pill">Source: LiverTox (NBK547852) \u2014 live chapter fetch when online</span>\n'
    '    <span class="pill">Full chapter text inside \u2014 1,378 of 1,379 chapters (offline fallback)</span>\n'
    r'    <span class="pill" id="liveStatus">Checking book version\u2026</span>'
)

# Sentence-level footer updates (offline -> live). The v6 pre-fill sentence
# is deliberately NOT in this list, so it passes through untouched.
# NOTE: the offline footer contains literal backslash-u sequences, so the
# source strings below are raw strings.
FOOTER_REPLACEMENTS = [
    (r"1,378 of the 1,379 chapters have their full text in this file \u2014 tap \u201cFull LiverTox chapter\u201d on any result to read it, including the introduction,",
     r"1,378 of the 1,379 chapters have their full text stored in this file. When you open a chapter, this page first tries to fetch the current chapter text live from LiverTox; if you are offline or LiverTox does not answer, it shows the stored 1 Dec 2026 text instead. A line under each chapter says whether you are reading the live text or the snapshot. Tap \u201cFull LiverTox chapter\u201d on any result to read it, including the introduction,"),
    (r"The one remaining chapter (Marstacimab, added after the 1 Dec snapshot) is listed but its text is not included; the chapter images",
     r"The one remaining chapter (Marstacimab, added after the 1 Dec snapshot) has no stored text, so it can only be read when the live fetch succeeds. The chapter images"),
    (r"only their captions and descriptions. 1,169 chapters state",
     r"only their captions and descriptions, and the live fetch does not load them either. 1,169 chapters state"),
    (r"This page is an offline snapshot for quick checking",
     r"The stored text is an offline snapshot for quick checking"),
]
# The v6 pre-fill sentence that must survive the footer update.
V6_PREFILL_SENTENCE = (
    "For most chapters the Typical latency and Pattern of injury on each result card "
    "are pre-filled from the chapter text, with one or two preview sentences under the card, "
    "so the key facts can be read without opening the full chapter; where a chapter states "
    "no typical latency or pattern, or no liver injury has been reported, the card says so instead."
)

CHAPTERHTML_OLD = "if(!a.nbk||!LIVERTOX_CONTENT_INDEX[a.nbk]) return"
CHAPTERHTML_NEW = "if(!a.nbk) return"

# Boundary regex for the offline toggle listener: from its opening line to
# its closing "},true);" — deliberately NOT a verbatim match.
TOGGLE_LISTENER_RE = re.compile(
    r"document\.addEventListener\('toggle',function\(e\)\{.*?\n\},true\);", re.S
)


def split_module(module_text):
    """Split live_module.js into (module_part, listener_part) on its markers."""
    i = module_text.find(MODULE_MARKER)
    j = module_text.find(LISTENER_MARKER)
    if i < 0 or j < 0 or j <= i:
        raise AssertionError("live_module.js markers not found")
    module_part = module_text[i + len(MODULE_MARKER):j]
    listener_part = module_text[j + len(LISTENER_MARKER):]
    # Module part: strip the single newline that follows the marker line,
    # keep everything else (it ends with the blank line before the listener).
    if module_part.startswith("\n"):
        module_part = module_part[1:]
    # Listener part: strip the newline after the marker line and one
    # trailing newline; the listener itself ends with "},true);".
    if listener_part.startswith("\n"):
        listener_part = listener_part[1:]
    listener_part = listener_part.rstrip("\n")
    assert module_part.startswith("/* Speed:"), "live module body does not start as expected"
    assert module_part.rstrip("\n").endswith("})();"), "live module body does not end as expected"
    assert listener_part.startswith("document.addEventListener('toggle'"), "live listener does not start as expected"
    assert listener_part.endswith("},true);"), "live listener does not end as expected"
    return module_part, listener_part


def replace_once(text, old, new, what):
    if old not in text:
        raise AssertionError("anchor not found for %s" % what)
    if text.count(old) != 1:
        raise AssertionError("anchor not unique for %s (x%d)" % (what, text.count(old)))
    return text.replace(old, new, 1)


def build(input_path, module_path, output_path):
    t = Path(input_path).read_text(encoding="utf-8")
    module_text = Path(module_path).read_text(encoding="utf-8")
    module_part, listener_part = split_module(module_text)

    # 1. livesrc CSS.
    t = replace_once(t, LIVESRC_ANCHOR, LIVESRC_ANCHOR + "\n" + LIVESRC_CSS, ".livesrc CSS")

    # 2. H1 LIVE badge + sourcebar pills.
    t = replace_once(t, H1_OLD, H1_NEW, "H1 LIVE badge")
    t = replace_once(t, PILLS_OLD, PILLS_NEW, "sourcebar pills")

    # 3. Footer, sentence by sentence; the v6 pre-fill sentence must survive.
    assert V6_PREFILL_SENTENCE in t, "v6 pre-fill sentence missing from input footer"
    for old, new in FOOTER_REPLACEMENTS:
        t = replace_once(t, old, new, "footer sentence: %s..." % old[:50])
    assert V6_PREFILL_SENTENCE in t, "v6 pre-fill sentence LOST by the footer update"

    # 4. chapterHtml: always render <details> when an nbk exists.
    t = replace_once(t, CHAPTERHTML_OLD, CHAPTERHTML_NEW, "chapterHtml nbk gate")

    # 5. Toggle listener -> live module + live-first listener (boundary regex).
    m = TOGGLE_LISTENER_RE.search(t)
    if not m:
        raise AssertionError("offline toggle listener not found (boundary regex)")
    t = t[:m.start()] + module_part + listener_part + t[m.end():]

    assert 'id="liveStatus"' in t
    assert "fetchLiveChapter" in t and "parseLiveJats" in t and "prefetchSelected" in t

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(t, encoding="utf-8")
    return {"output_chars": len(t), "output_path": str(output_path)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the LIVE Liver Toxicity Checker HTML from the offline HTML + live_module.js.")
    ap.add_argument("--input", default="./Liver_Toxicity_Checker_offline.html", help="offline HTML (output of build_offline.py)")
    ap.add_argument("--module", default="./live_module.js", help="live JavaScript module")
    ap.add_argument("--output", default="./Liver_Toxicity_Checker_LIVE.html", help="output HTML path")
    args = ap.parse_args(argv)
    info = build(args.input, args.module, args.output)
    print("built %(output_path)s (%(output_chars)d chars)" % info)
    print("live features: hedged live fetch, JATS parser, snapshot-first rendering, #liveStatus book check, prefetch (max 5); v6 footer pre-fill sentence preserved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
