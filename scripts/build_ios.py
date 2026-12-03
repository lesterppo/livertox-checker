#!/usr/bin/env python3
"""Build the iOS version of the Liver Toxicity Checker from the offline file.

Adapted from the surviving /tmp/build_livertox_ios.py (2026-12-04), with
input/output paths parameterized and every step idempotent so the script is
re-runnable (on the offline file, or on an already-iOS file, which it leaves
unchanged apart from re-writing the same bytes).

Why iOS struggles with the stock file:
- The Google Fonts <link> tags are render-blocking external requests; on iOS
  (slow/offline network, or the Files app preview) the page can sit blank or
  never finish loading.
- The Files app opens HTML in Quick Look, which does not run JavaScript, so
  the search/decompression never runs. The file must be opened in Safari.
- No web-app meta tags, so "Add to Home Screen" does not give a clean app.

Fix (built from the OFFLINE file, which needs no network at all):
1. Remove the Google Fonts links; use the iOS system font stack
   (-apple-system / San Francisco + PingFang TC for Chinese).
2. Add iOS web-app meta tags (apple-mobile-web-app-capable, title,
   theme-color, format-detection) so Add to Home Screen runs it fullscreen
   like an app.
3. Add a small iOS-only help card (shown on iPhone/iPad, dismissible) that
   explains: open in Safari via Share, then Share -> Add to Home Screen.
4. Add a <noscript> block: WhatsApp/Files open HTML in a preview that does
   NOT run JavaScript, so the JS-driven card never appears there. The
   <noscript> text IS shown in that preview, so the recipient still sees
   what to do.
5. Add a DecompressionStream support guard: if the iOS version is too old
   to decompress the embedded chapters, show a clear message instead of a
   blank page.

Usage:
    python3 build_ios.py [--input OFFLINE] [--output IOS] [--extract-js PATH]
Defaults: --input ./Liver_Toxicity_Checker_offline.html
          --output ./Liver_Toxicity_Checker_iOS.html
"""
import argparse
import re
import sys
from pathlib import Path

SYS_SANS = '-apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang TC","PingFang HK","Noto Sans TC",system-ui,sans-serif'
SYS_DISP = '-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang TC","PingFang HK",system-ui,sans-serif'

FONT_LINKS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
    '<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700;9..144,900&family=Inter:wght@400;500;600;700&family=Noto+Sans+TC:wght@400;500;700&display=swap" rel="stylesheet">\n'
)

FONT_REPLACEMENTS = [
    ('font-family:Inter,"Noto Sans TC",system-ui,sans-serif', 'font-family:' + SYS_SANS),
    ('font-family:Fraunces,serif', 'font-family:' + SYS_DISP),
    ('font-family:"Noto Sans TC",sans-serif', 'font-family:"PingFang TC","PingFang HK","Noto Sans TC",sans-serif'),
]

VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"/>\n'
IOS_META = (
    VIEWPORT
    + '<meta name="apple-mobile-web-app-capable" content="yes"/>\n'
    + '<meta name="mobile-web-app-capable" content="yes"/>\n'
    + '<meta name="apple-mobile-web-app-status-bar-style" content="default"/>\n'
    + '<meta name="apple-mobile-web-app-title" content="LiverTox Checker"/>\n'
    + '<meta name="theme-color" content="#0E4D4A"/>\n'
    + '<meta name="format-detection" content="telephone=no"/>\n'
)

NOSCRIPT_HTML = """<noscript><div class="card" style="margin:0 0 16px;border:2px solid #0E4D4A">
  <b style="font-size:15px">To use this checker, open this file in Safari.</b>
  <p style="margin:6px 0 0;font-size:14px;color:var(--muted)">This preview (from WhatsApp or Files) cannot run the checker. Tap the <b>Share</b> button, choose <b>Open in Safari</b>, then tap Share again and <b>Add to Home Screen</b> to keep it as an app. It works fully offline once saved, and needs iOS 16.4 or later.</p>
</div></noscript>

"""

HELP_HTML = """<div id="iosHelp" class="card" style="display:none;margin:0 0 16px;border:1px solid var(--line)">
  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px">
    <div>
      <b style="font-size:15px">On iPhone / iPad?</b>
      <p style="margin:6px 0 0;font-size:14px;color:var(--muted)">If this page looks empty or does not respond, it was opened in a preview (WhatsApp or Files), which cannot run this checker. Tap the <b>Share</b> button, choose <b>Open in Safari</b>, then tap Share again and <b>Add to Home Screen</b> to keep it as an app on your home screen. It works fully offline once saved.</p>
      <p id="iosCompat" style="margin:6px 0 0;font-size:14px;color:var(--muted)"></p>
    </div>
    <button id="iosHelpDismiss" aria-label="Dismiss" style="flex:none;border:1px solid var(--line);background:var(--surface);border-radius:999px;width:32px;height:32px;font-size:16px;line-height:1;cursor:pointer;color:var(--muted)">&times;</button>
  </div>
</div>

"""

HELP_JS = """
// ---- iOS help + compatibility guard (iOS version only) ----
(function(){
  var isIOS = /iPhone|iPad|iPod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  var dismissed = false;
  try { dismissed = localStorage.getItem('lt_ios_help_dismissed') === '1'; } catch(e){}
  var card = document.getElementById('iosHelp');
  if (isIOS && card && !dismissed) {
    card.style.display = 'block';
    var btn = document.getElementById('iosHelpDismiss');
    if (btn) btn.addEventListener('click', function(){
      card.style.display = 'none';
      try { localStorage.setItem('lt_ios_help_dismissed', '1'); } catch(e){}
    });
  }
  // DecompressionStream is needed to open the embedded chapters (iOS 16.4+).
  var compat = document.getElementById('iosCompat');
  if (typeof DecompressionStream === 'undefined') {
    var msg = 'This device cannot open the chapter text: it needs iOS 16.4 or later (or a modern browser). Please update iOS and reopen this file in Safari.';
    if (compat) compat.textContent = msg;
    if (card) card.style.display = 'block';
    var sm = document.getElementById('statusMsg');
    if (sm) sm.textContent = msg;
  }
})();
"""


def build(input_path, output_path):
    t = Path(input_path).read_text(encoding="utf-8")
    orig_len = len(t)
    steps = []

    # ---- 1. remove the Google Fonts links (render-blocking, external) ----
    if "fonts.googleapis" in t:
        assert FONT_LINKS in t, "Google Fonts links not found in expected form"
        t = t.replace(FONT_LINKS, "", 1)
        steps.append("removed Google Fonts links")
    else:
        steps.append("Google Fonts links already gone")

    # ---- 2. system font stacks (iOS San Francisco + PingFang TC) ----
    for old, new in FONT_REPLACEMENTS:
        n = t.count(old)
        t = t.replace(old, new)
        steps.append("font-family replaced: %s (x%d)" % (old[:40], n))

    # ---- 3. iOS web-app meta tags (after the viewport meta) ----
    if "apple-mobile-web-app-capable" in t:
        steps.append("iOS web-app meta tags already present")
    else:
        assert VIEWPORT in t, "viewport meta not found"
        t = t.replace(VIEWPORT, IOS_META, 1)
        steps.append("added iOS web-app meta tags")

    # ---- 4. <noscript> instructions + iOS help card ----
    if 'id="iosHelp"' in t:
        steps.append("iOS help card already present")
    else:
        anchor = "</header>\n\n<main class=\"wrap\">"
        assert anchor in t, "header/main anchor not found"
        t = t.replace(anchor, "</header>\n\n" + NOSCRIPT_HTML + HELP_HTML + '<main class="wrap">', 1)
        steps.append("added <noscript> instructions (visible in WhatsApp/Files preview) + iOS help card")

    # ---- 5. iOS help + DecompressionStream guard JS ----
    if "lt_ios_help_dismissed" in t:
        steps.append("iOS help + compatibility JS already present")
    else:
        m = re.search(r"<script>(.*)</script>", t, flags=re.S)
        assert m, "main script not found"
        t = t[:m.start(1)] + m.group(1) + HELP_JS + t[m.end(1):]
        steps.append("added iOS help + compatibility JS")

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(t, encoding="utf-8")
    return {"output_chars": len(t), "orig_chars": orig_len, "output_path": str(output_path), "steps": steps}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the iOS Liver Toxicity Checker HTML from the offline HTML.")
    ap.add_argument("--input", default="./Liver_Toxicity_Checker_offline.html", help="offline HTML (output of build_offline.py)")
    ap.add_argument("--output", default="./Liver_Toxicity_Checker_iOS.html", help="output HTML path")
    ap.add_argument("--extract-js", default=None, help="optional path to write the extracted main <script> for a syntax check")
    args = ap.parse_args(argv)
    info = build(args.input, args.output)
    for s in info["steps"]:
        print(s)
    print("wrote %(output_path)s (%(output_chars)d chars; input was %(orig_chars)d)" % info)
    print("remaining googleapis refs: %d | <a href: %d" % (
        Path(args.output).read_text(encoding="utf-8").count("fonts.googleapis"),
        Path(args.output).read_text(encoding="utf-8").count("<a href")))
    if args.extract_js:
        t = Path(args.output).read_text(encoding="utf-8")
        m = re.search(r"<script>(.*)</script>", t, flags=re.S)
        Path(args.extract_js).write_text(m.group(1), encoding="utf-8")
        print("main script extracted to %s for syntax check" % args.extract_js)
    return 0


if __name__ == "__main__":
    sys.exit(main())
