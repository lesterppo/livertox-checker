/* live_module.js — live-fetch JavaScript for the LIVE Liver Toxicity Checker.
 *
 * Extracted verbatim from Liver_Toxicity_Checker_LIVE.html (the live module
 * inserted before the chapter toggle listener, plus the live-first toggle
 * listener itself, delimited below). build_live.py splits this file on the
 * marker comments and inserts the two parts into the offline HTML.
 *
 * What it does:
 *  - fetchLiveChapter(nbk): HEDGED fetch of the current chapter from NCBI
 *    Books (?report=xml). The direct request starts at once; if unanswered
 *    after 1.5 s the allorigins CORS proxy starts too. First valid chapter
 *    wins; the other is aborted via AbortController. Per-attempt timeout
 *    8 s. A parsed chapter is valid only if its plain text is > 100 chars;
 *    pages containing "reCAPTCHA" are rejected.
 *  - JATS XML parser (liveCleanText / liveConvertTable / liveConvertRefList /
 *    liveConvertBlock / liveSectionHtml / parseLiveJats), a port of the
 *    Python chapter extractor: same sections, tables, refs, figure captions;
 *    links stripped; renders the Introduction WITH its <h5> heading.
 *    parseLiveHtml is a best-effort fallback for the plain chapter page.
 *  - Snapshot-first rendering (live toggle listener): the embedded snapshot
 *    is shown at once with badge "Snapshot · … — checking for a live
 *    update…", swapped for live text ("Live · fetched from LiverTox on
 *    [date time]") when it arrives; on failure the snapshot stays with
 *    "… — live fetch unavailable". Marstacimab (no snapshot) shows
 *    "Fetching the live chapter from LiverTox…" while waiting.
 *  - #liveStatus sourcebar pill: checks the LitArch file_list.csv (which
 *    sends Access-Control-Allow-Origin: *) and reports the book version,
 *    or that a newer version exists.
 *  - Prefetching: after the result list renders (doCheck is wrapped),
 *    background live fetches for the selected agents' chapters, max 5,
 *    deduped via LIVE_CACHE + LIVE_INFLIGHT.
 *
 * HONEST LIMIT: NCBI serves a reCAPTCHA to datacenter IPs, so the live
 * fetch was verified only with mocked fetch, never against the real site
 * from a datacenter IP. From the sandbox, allorigins returned HTTP 522
 * and codetabs HTTP 522, and corsproxy.io needs an API key. The live
 * path should be tested from a real browser / residential IP.
 *
 * This is a page fragment, not a standalone script: it expects the
 * offline checker's globals (LIVERTOX_CONTENT, LIVERTOX_CONTENT_READY,
 * LIVERTOX_CONTENT_INDEX, collapseChapterSections, AGENTS, selected,
 * doCheck). It is still syntactically valid JavaScript on its own
 * (node --check passes).
 */

// ==== LIVE MODULE ====
/* Speed: the live fetch is HEDGED — the direct NCBI request starts at once,
   and if it has not answered after 1.5s the proxy request starts too; the
   first one to return a valid chapter wins and the other is aborted. This
   cuts the worst case (direct blocked/slow) from ~16s sequential to ~2s.
   Chapters are also PREFETCHED in the background as soon as a drug is
   selected (doCheck is wrapped), so by the time the chapter is opened the
   live text is often already in LIVE_CACHE. And the chapter panel now shows
   the stored snapshot instantly while the live fetch runs, then swaps in the
   live text when it arrives — nothing to stare at. */
var LIVE_CACHE = {};
var LIVE_INFLIGHT = {};
function liveTryOne(url, ctl){
  return new Promise(function(resolve){
    var to = null;
    try{ to = setTimeout(function(){ try{ if(ctl) ctl.abort(); }catch(e){} resolve(null); }, 8000); }catch(e){}
    var opts = {};
    if(ctl) opts.signal = ctl.signal;
    fetch(url, opts).then(function(res){
      if(to) clearTimeout(to);
      if(!res.ok){ resolve(null); return; }
      res.text().then(function(txt){
        if(!txt || /recaptcha/i.test(txt)){ resolve(null); return; }
        var html = parseLiveJats(txt) || parseLiveHtml(txt);
        if(html && html.replace(/<[^>]+>/g,'').trim().length > 100) resolve(html);
        else resolve(null);
      }).catch(function(){ resolve(null); });
    }).catch(function(){ if(to) clearTimeout(to); resolve(null); });
  });
}
function fetchLiveChapter(nbk){
  var xmlUrl = 'https://www.ncbi.nlm.nih.gov/books/'+nbk+'/?report=xml';
  var proxyUrl = 'https://api.allorigins.win/raw?url='+encodeURIComponent(xmlUrl);
  var ctl1 = null, ctl2 = null;
  try{ ctl1 = new AbortController(); }catch(e){}
  try{ ctl2 = new AbortController(); }catch(e){}
  var done = false, settled = 0;
  return new Promise(function(resolve){
    function finish(html){
      if(done) return;
      done = true;
      try{ if(ctl1) ctl1.abort(); }catch(e){}
      try{ if(ctl2) ctl2.abort(); }catch(e){}
      resolve(html);
    }
    function failed(){
      settled++;
      if(settled >= 2) finish(null);
    }
    liveTryOne(xmlUrl, ctl1).then(function(h){ if(h) finish(h); else failed(); });
    setTimeout(function(){
      if(done) return;
      liveTryOne(proxyUrl, ctl2).then(function(h){ if(h) finish(h); else failed(); });
    }, 1500);
  });
}
/* Prefetch: fetch the live chapter for each currently selected drug in the
   background, so opening it is instant. Capped at 5, deduped via the cache
   and the in-flight set; never blocks the UI. */
function prefetchLive(nbk){
  if(!nbk || LIVE_CACHE[nbk] || LIVE_INFLIGHT[nbk]) return;
  LIVE_INFLIGHT[nbk] = true;
  fetchLiveChapter(nbk).then(function(html){
    delete LIVE_INFLIGHT[nbk];
    if(html) LIVE_CACHE[nbk] = html;
  }).catch(function(){ delete LIVE_INFLIGHT[nbk]; });
}
function prefetchSelected(){
  try{
    var list = (typeof selected !== 'undefined' && selected) ? selected : [];
    var n = 0;
    list.forEach(function(s){
      if(n >= 5) return;
      var a = AGENTS.find(function(x){ return x.id === s.id; });
      if(a && a.nbk){ n++; prefetchLive(a.nbk); }
    });
  }catch(e){}
}
/* Wrap doCheck: whenever the result list is (re)rendered, start prefetching
   the live chapters for the drugs on screen. */
(function(){
  if(typeof doCheck !== 'function') return;
  var _dc = doCheck;
  doCheck = function(){
    var r = _dc.apply(this, arguments);
    setTimeout(prefetchSelected, 50);
    return r;
  };
})();
var LIVE_KEEP = ['OVERVIEW','Introduction','Background','Hepatotoxicity','Mechanism of Injury','Outcome and Management','CASE REPORTS','PRODUCT INFORMATION','CHEMICAL FORMULA AND STRUCTURE','CITED REFERENCES','ANNOTATED BIBLIOGRAPHY','OTHER REFERENCE LINKS'];
var LIVE_DROP_LINK_TEXT = ['PubMed Citation','COMPLETE LABELING','Contact Us'];

function liveEsc(s){ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function liveCleanText(x){
  x = x.replace(/<xref[^>]*>(.*?)<\/xref>/gs, '$1');
  x = x.replace(/<ext-link[^>]*>(.*?)<\/ext-link>/gs, function(m, inner){
    var t = inner.replace(/<[^>]+>/g,'').trim();
    if(/http/.test(t) || LIVE_DROP_LINK_TEXT.indexOf(t) >= 0) return '';
    return inner;
  });
  x = x.replace(/<(sup|sub|i|b|em|strong|bold|italic)>/g, function(m, t){ return '@@'+(t==='bold'?'b':t==='italic'?'i':t)+'@@'; });
  x = x.replace(/<\/(sup|sub|i|b|em|strong|bold|italic)>/g, function(m, t){ return '@@/ '+(t==='bold'?'b':t==='italic'?'i':t)+'@@'; });
  // fix the space introduced above (keep markers tight)
  x = x.replace(/@@\/ /g, '@@/');
  x = x.replace(/<[^>]+>/g, ' ');
  // decode common entities
  var ta = document.createElement('textarea'); ta.innerHTML = x; x = ta.value;
  x = x.replace(/https?:\/\/\S+/g, '');
  x = x.replace(/\bwww\.\S+/g, '');
  x = x.replace(/\s+/g, ' ').trim();
  x = liveEsc(x);
  ['sup','sub','i','b','em','strong'].forEach(function(tag){
    x = x.split('@@'+tag+'@@').join('<'+tag+'>').split('@@/'+tag+'@@').join('</'+tag+'>');
  });
  return x;
}
function liveTidyCitation(x){
  x = x.replace(/\s+([,.;:)\]])/g, '$1');
  x = x.replace(/([(])\s+/g, '$1');
  x = x.replace(/\s+-\s+/g, '-');
  x = x.replace(/\s+/g, ' ').trim();
  return x;
}
function liveConvertTable(tw){
  var out = [];
  var cap = tw.match(/<caption>([\s\S]*?)<\/caption>/);
  if(cap){ var ct = liveCleanText(cap[1]); if(ct) out.push('<caption>'+ct+'</caption>'); }
  var tm = tw.match(/<table[^>]*>([\s\S]*?)<\/table>/);
  if(!tm) return '';
  var tbl = tm[1].replace(/<colgroup>[\s\S]*?<\/colgroup>/g, '').replace(/<col[^>]*\/?>/g, '');
  var rows = [];
  ['thead','tbody','tfoot'].forEach(function(part){
    var pm = tbl.match(new RegExp('<'+part+'[^>]*>([\\s\\S]*?)</'+part+'>'));
    if(!pm) return;
    var rhtml = [];
    var trRe = /<tr[^>]*>([\s\S]*?)<\/tr>/g, rm;
    while((rm = trRe.exec(pm[1]))){
      var cells = [];
      var cellRe = /<(th|td)((?:\s[^>]*)?)>([\s\S]*?)<\/\1>/g, cm;
      while((cm = cellRe.exec(rm[1]))){
        var tag = cm[1], attrs = cm[2], inner = cm[3];
        var hasGraphic = inner.indexOf('<graphic') >= 0 || inner.indexOf('object-type="image"') >= 0 || inner.indexOf('ext-image-back-link') >= 0;
        inner = inner.replace(/<break\/>/g,'<br>').replace(/<break \/>/g,'<br>');
        var keep = '';
        ['rowspan','colspan'].forEach(function(a){
          var am = attrs.match(new RegExp(a+'="(\\d+)"'));
          if(am) keep += ' '+a+'="'+am[1]+'"';
        });
        var ctxt = liveCleanText(inner);
        if(!ctxt && hasGraphic) ctxt = '[structure diagram]';
        cells.push('<'+tag+keep+'>'+ctxt+'</'+tag+'>');
      }
      if(cells.length) rhtml.push('<tr>'+cells.join('')+'</tr>');
    }
    if(rhtml.length) rows.push('<'+part+'>'+rhtml.join('')+'</'+part+'>');
  });
  if(!rows.length) return '';
  out.push('<table>'+rows.join('')+'</table>');
  var foot = tw.match(/<table-wrap-foot>([\s\S]*?)<\/table-wrap-foot>/);
  if(foot){ var ft = liveCleanText(foot[1]); if(ft) out.push('<p class="tfn">'+ft+'</p>'); }
  return out.join('');
}
function liveConvertRefList(xml){
  var out = [];
  var refRe = /<ref[^>]*>([\s\S]*?)<\/ref>/g, m, i = 0;
  while((m = refRe.exec(xml))){
    i++;
    var inner = m[1];
    var labelM = inner.match(/<label>([\s\S]*?)<\/label>/);
    var label = labelM ? liveCleanText(labelM[1]) : String(i);
    var ann = '';
    var am = inner.match(/<annotation>([\s\S]*?)<\/annotation>/);
    if(am){
      var at = liveCleanText(am[1]);
      if(at) ann = ' <i>'+at+'</i>';
      inner = inner.replace(am[0], '');
    }
    inner = inner.replace(/<pub-id[^>]*pub-id-type="pmid"[^>]*>([\s\S]*?)<\/pub-id>/g, 'PMID: $1');
    inner = inner.replace(/<pub-id[^>]*pub-id-type="doi"[^>]*>([\s\S]*?)<\/pub-id>/g, 'doi: $1');
    var cm = inner.match(/<mixed-citation[^>]*>([\s\S]*?)<\/mixed-citation>/);
    var cit = cm ? liveTidyCitation(liveCleanText(cm[1])) : liveTidyCitation(liveCleanText(inner));
    if(!cit) continue;
    out.push('<p class="ref"><span class="ref-n">'+label+'.</span> '+cit+ann+'</p>');
  }
  return out.join('');
}
function liveConvertBlock(xml){
  var out = [];
  var tables = xml.match(/<table-wrap[\s\S]*?<\/table-wrap>/g) || [];
  var x = xml.replace(/<table-wrap[\s\S]*?<\/table-wrap>/g, '\n@@TABLE@@\n');
  var figs = [];
  x = x.replace(/<fig[^>]*>[\s\S]*?<\/fig>/g, function(m){
    var cap = m.match(/<caption>([\s\S]*?)<\/caption>/);
    var capTxt = '';
    if(cap){
      var ps = cap[1].match(/<p>([\s\S]*?)<\/p>/g) || [];
      capTxt = ps.map(function(p){ return liveCleanText(p.replace(/^<p>/,'').replace(/<\/p>$/,'')); }).filter(Boolean).join(' ');
    }
    var ld = m.match(/<long-desc>([\s\S]*?)<\/long-desc>/);
    var ldTxt = ld ? liveCleanText(ld[1]) : '';
    var bits = [];
    if(capTxt) bits.push(capTxt);
    if(ldTxt && ldTxt !== capTxt) bits.push(ldTxt);
    if(!bits.length) return '';
    figs.push('<p class="figcap"><b>Figure.</b> '+bits.join(' ')+'</p>');
    return '\n@@FIG'+(figs.length-1)+'@@\n';
  });
  x = x.replace(/<related-object[^>]*>[\s\S]*?<\/related-object>/g, '');
  x = x.replace(/<disp-formula[\s\S]*?<\/disp-formula>/g, '');
  x = x.replace(/<fn[^>]*>[\s\S]*?<\/fn>/g, '');
  var parts = x.split('@@TABLE@@');
  var ti = 0;
  parts.forEach(function(part, pi){
    part = part.replace(/<list[^>]*>([\s\S]*?)<\/list>/g, function(m, inner){
      var items = inner.match(/<list-item>([\s\S]*?)<\/list-item>/g) || [];
      var lis = items.map(function(it){ return '<li>'+liveCleanText(it.replace(/^<list-item>/,'').replace(/<\/list-item>$/,''))+'</li>'; }).filter(function(li){ return li.replace(/<[^>]+>/g,'').trim(); }).join('');
      return lis ? '<ul>'+lis+'</ul>' : '';
    });
    var pRe = /<p>([\s\S]*?)<\/p>|@@FIG(\d+)@@/g, pm;
    while((pm = pRe.exec(part))){
      if(pm[2] !== undefined){ out.push(figs[parseInt(pm[2],10)]); continue; }
      var txt = liveCleanText(pm[1]);
      if(txt) out.push('<p>'+txt+'</p>');
    }
    var rl = liveConvertRefList(part);
    if(rl) out.push(rl);
    if(pi < parts.length - 1 && ti < tables.length){
      var th = liveConvertTable(tables[ti]); ti++;
      if(th) out.push(th);
    }
  });
  return out;
}
function liveSectionHtml(title, inner){
  var parts = ['<h4>'+liveEsc(title)+'</h4>'];
  var subs = [];
  var subRe = /<sec[^>]*>\s*<title>([^<]+)<\/title>([\s\S]*?)<\/sec>/g, sm;
  while((sm = subRe.exec(inner))) subs.push([sm[1].trim(), sm[2]]);
  if(subs.length){
    var pre = inner.slice(0, inner.indexOf('<sec'));
    parts = parts.concat(liveConvertBlock(pre));
    subs.forEach(function(s){
      parts.push('<h5>'+liveEsc(s[0])+'</h5>');
      parts = parts.concat(liveConvertBlock(s[1]));
    });
  } else {
    parts = parts.concat(liveConvertBlock(inner));
  }
  return parts.join('');
}
function parseLiveJats(xml){
  // not a JATS chapter (reCAPTCHA / HTML / error page)
  if(!xml || /recaptcha/i.test(xml) || xml.indexOf('<book-part-meta>') < 0) return null;
  var allSecs = [];
  var secRe = /<sec[^>]*>\s*<title>([^<]+)<\/title>([\s\S]*?)<\/sec>/g, sm;
  while((sm = secRe.exec(xml))) allSecs.push([sm[1].trim(), sm[2]]);
  var kept = allSecs.filter(function(s){ return LIVE_KEEP.indexOf(s[0]) >= 0; });
  if(!kept.length){
    kept = allSecs.filter(function(s){
      var u = s[0].toUpperCase();
      return u.indexOf('BIBLIOGRAPHY') < 0 && u.indexOf('REFERENCE') < 0 && s[0].indexOf('Disclaimer') !== 0;
    });
  }
  var htmlParts = kept.map(function(s){ return liveSectionHtml(s[0], s[1]); });
  if(!htmlParts.join('').replace(/<[^>]+>/g,'').trim()){
    var bm = xml.match(/<body>([\s\S]*)<\/body>/);
    if(bm){
      var bodyHtml = liveSectionHtml('Overview', bm[1]);
      if(/<p>|<table>|<ul>/.test(bodyHtml)) htmlParts.push(bodyHtml);
    }
  }
  var html = htmlParts.join('');
  if(!html.replace(/<[^>]+>/g,'').trim()) return null;
  return html;
}
function parseLiveHtml(htmlText){
  // best-effort extraction from the plain NCBI chapter page (used only when
  // ?report=xml did not return JATS). Returns null if nothing useful found.
  if(!htmlText || /recaptcha/i.test(htmlText)) return null;
  var doc;
  try{ doc = new DOMParser().parseFromString(htmlText, 'text/html'); }catch(e){ return null; }
  var main = doc.querySelector('#main-content') || doc.querySelector('article') || doc.querySelector('main') || doc.querySelector('.content');
  if(!main) return null;
  // drop navigation / sidebars / scripts
  main.querySelectorAll('nav, aside, script, style, header, footer, .sidebar, .toc').forEach(function(n){ n.remove(); });
  var out = [];
  main.querySelectorAll('h2, h3, h4, p, li, table').forEach(function(n){
    var tag = n.tagName.toLowerCase();
    if(tag === 'li') return; // lists handled via their parent below
    if(tag === 'table'){
      var rows = [];
      n.querySelectorAll('tr').forEach(function(tr){
        var cells = [];
        tr.querySelectorAll('th, td').forEach(function(c){ cells.push('<td>'+liveEsc(c.textContent.trim())+'</td>'); });
        if(cells.length) rows.push('<tr>'+cells.join('')+'</tr>');
      });
      if(rows.length) out.push('<table>'+rows.join('')+'</table>');
      return;
    }
    var txt = n.textContent.replace(/\s+/g,' ').trim();
    if(!txt || /^(on this page|contents|search livertox|ncbi bookshelf)/i.test(txt)) return;
    if(tag === 'h2' || tag === 'h3' || tag === 'h4') out.push('<h4>'+liveEsc(txt)+'</h4>');
    else out.push('<p>'+liveEsc(txt)+'</p>');
  });
  var html = out.join('');
  var plain = html.replace(/<[^>]+>/g,'').trim();
  if(plain.length < 500) return null;
  return html;
}
/* book-version check: LitArch file_list.csv is CORS-enabled */
(function(){
  var el = document.getElementById('liveStatus');
  if(!el) return;
  fetch('https://ftp.ncbi.nlm.nih.gov/pub/litarch/file_list.csv').then(function(r){
    if(!r.ok) throw new Error('http '+r.status);
    return r.text();
  }).then(function(txt){
    var m = txt.match(/livertox_NBK547852\.tar\.gz.*?,NBK547852,(\d{4}-\d{2}-\d{2})/);
    if(!m){ el.textContent = 'Book version: check unavailable'; return; }
    var d = m[1];
    if(d === '2026-12-01') el.textContent = 'Book version: 1 Dec 2026 (latest)';
    else el.textContent = 'A newer LiverTox book is available ('+d+') — this file uses 1 Dec 2026';
  }).catch(function(){ el.textContent = 'Book version: check unavailable (offline?)'; });
})();

// ==== LIVE TOGGLE LISTENER (replaces the offline toggle listener) ====
document.addEventListener('toggle',function(e){
  var d=e.target;
  if(!d||!d.classList||!d.classList.contains('lt')||!d.open) return;
  var body=d.querySelector('.lt-body');
  if(!body||body.getAttribute('data-filled')) return;
  var nbk=d.getAttribute('data-nbk');
  body.setAttribute('data-filled','1');
  function showLive(html){
    var now=new Date();
    var when=now.toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})+' '+now.toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit'});
    body.innerHTML=html;
    collapseChapterSections(body);
    var lp=document.createElement('p');
    lp.className='livesrc';
    lp.textContent='Live \u00b7 fetched from LiverTox on '+when;
    body.appendChild(lp);
  }
  function showSnapshot(checking){
    if(!LIVERTOX_CONTENT){ body.innerHTML='<p style="font-size:13px;color:var(--muted)">Chapter text could not be loaded in this browser.</p>'; return false; }
    var c=LIVERTOX_CONTENT[nbk];
    if(!c){ return false; }
    var note=checking?'Snapshot \u00b7 LiverTox text as of 1 Dec 2026 \u2014 checking for a live update\u2026':'Snapshot \u00b7 LiverTox text as of 1 Dec 2026 \u2014 live fetch unavailable';
    body.innerHTML=c;
    collapseChapterSections(body);
    var sp=document.createElement('p');
    sp.className='livesrc';
    sp.textContent=note;
    body.appendChild(sp);
    return true;
  }
  if(LIVE_CACHE[nbk]){ showLive(LIVE_CACHE[nbk]); return; }
  var ready=LIVERTOX_CONTENT?Promise.resolve():LIVERTOX_CONTENT_READY;
  // show the stored snapshot at once so there is no wait; swap in the live
  // text when (and only when) it arrives.
  ready.then(function(){
    var hasSnap=showSnapshot(true);
    if(!hasSnap) body.innerHTML='<p style="font-size:13px;color:var(--muted)">Fetching the live chapter from LiverTox\u2026</p>';
    fetchLiveChapter(nbk).then(function(html){
      if(html){ LIVE_CACHE[nbk]=html; showLive(html); }
      else if(hasSnap){ showSnapshot(false); }
      else{ body.innerHTML='<p style="font-size:13px;color:var(--muted)">The full chapter text is not included for this entry.</p>'; }
    }).catch(function(){
      if(hasSnap){ showSnapshot(false); }
      else{ body.innerHTML='<p style="font-size:13px;color:var(--muted)">The full chapter text is not included for this entry.</p>'; }
    });
  },function(){
    body.innerHTML='<p style="font-size:13px;color:var(--muted)">Chapter text could not be loaded in this browser.</p>';
  });
},true);
