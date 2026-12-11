// Question content: cleaning, maths and images.
// The page's CSP allows no inline styles, so maths is shown as MathML (the browser draws it natively).
// 5th-edition questions are already MathML. TeX (\( \), \[ \], $$ $$ and, in RevisionDojo questions only, $ $) is turned into
// MathML by a local MathJax, loaded the first time a page really needs it. MathJax's own CHTML/SVG output is never used.
const MML = 'http://www.w3.org/1998/Math/MathML';

// ───────── MathJax (tex -> MathML only) ─────────
let mjPromise = null;
let mjFailedAt = 0;
function loadMathJax() {
  if (mjPromise) return mjPromise;
  if (Date.now() - mjFailedAt < 60000) return Promise.reject(new Error('MathJax is not available'));
  mjPromise = new Promise((resolve, reject) => {
    const fail = (why) => { mjPromise = null; mjFailedAt = Date.now(); reject(new Error(why)); };
    window.MathJax = {
      loader: { paths: { mathjax: '/vendor/mathjax' }, load: ['input/tex'] },
      tex: {
        packages: ['base', 'ams', 'newcommand', 'noundefined', 'require', 'autoload', 'configmacros'],
        formatError: (jax, err) => { throw err; }, // bad TeX becomes an error we catch, never an <merror>
        macros: { hfill: '\\quad' },
      },
      options: { enableMenu: false, enableAssistiveMml: false, enableExplorer: false, enableEnrichment: false, enableSpeech: false, enableComplexity: false },
      startup: { typeset: false },
    };
    const s = document.createElement('script');
    s.src = '/vendor/mathjax/startup.js';
    s.async = true;
    s.onerror = () => fail('MathJax did not load');
    const timer = setTimeout(() => fail('MathJax took too long to start'), 25000);
    s.onload = () => {
      const MJ = window.MathJax;
      if (!MJ || !MJ.startup || !MJ.startup.promise) { clearTimeout(timer); fail('MathJax did not start'); return; }
      MJ.startup.promise.then(() => { clearTimeout(timer); resolve(MJ); }).catch((e) => { clearTimeout(timer); fail(String(e && e.message || e)); });
    };
    document.head.appendChild(s);
  });
  return mjPromise;
}

const texCache = new Map();
let texQueue = Promise.resolve();
function texToMathML(tex, display) {
  const key = (display ? 'D' : 'I') + tex;
  if (texCache.has(key)) return Promise.resolve(texCache.get(key));
  // One at a time: loading a TeX extension on demand (\cancel, \boldsymbol...) must not overlap another conversion.
  const job = texQueue.then(async () => {
    const MJ = await loadMathJax();
    const mml = await MJ.tex2mmlPromise(tex, { display });
    const clean = mml.replace(/ data-[a-z-]+="[^"]*"/g, '');
    if (texCache.size > 4000) texCache.clear();
    texCache.set(key, clean);
    return clean;
  });
  texQueue = job.catch(() => {});
  return job;
}

// ───────── MathML fix-ups (MathML Core has no mfenced, no menclose, and only mathvariant="normal") ─────────
function mapChars(text, variant) {
  const rng = { bold: [0x1d400, 0x1d41a, 0x1d7ce], italic: [0x1d434, 0x1d44e, null], 'bold-italic': [0x1d468, 0x1d482, null], 'double-struck': [0x1d538, 0x1d552, 0x1d7d8] }[variant];
  if (!rng) return text;
  const dsHoles = { C: 'ℂ', H: 'ℍ', N: 'ℕ', P: 'ℙ', Q: 'ℚ', R: 'ℝ', Z: 'ℤ' };
  let out = '';
  for (const ch of text) {
    const c = ch.codePointAt(0);
    if (c >= 65 && c <= 90) out += variant === 'double-struck' && dsHoles[ch] ? dsHoles[ch] : String.fromCodePoint(rng[0] + c - 65);
    else if (c >= 97 && c <= 122) out += variant === 'italic' && ch === 'h' ? 'ℎ' : String.fromCodePoint(rng[1] + c - 97);
    else if (c >= 48 && c <= 57 && rng[2]) out += String.fromCodePoint(rng[2] + c - 48);
    else out += ch;
  }
  return out;
}
const ENCLOSE = { box: 'box', roundedbox: 'box', circle: 'box', left: 'left', right: 'right', top: 'top', bottom: 'bottom', longdiv: 'left top', actuarial: 'top right', radical: 'top' };

export function fixMath(root) {
  // mathvariant: map letters to the Unicode maths alphabets, then drop the attribute.
  root.querySelectorAll('[mathvariant]').forEach((el) => {
    const v = el.getAttribute('mathvariant');
    el.removeAttribute('mathvariant');
    if (!v || v === 'normal') { if (v === 'normal' && el.localName === 'mi') el.setAttribute('mathvariant', 'normal'); return; }
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) n.nodeValue = mapChars(n.nodeValue, v);
  });
  // mfenced -> mrow with fences and separators (inner ones first)
  [...root.querySelectorAll('mfenced')].reverse().forEach((el) => {
    const open = el.hasAttribute('open') ? el.getAttribute('open') : '(';
    const close = el.hasAttribute('close') ? el.getAttribute('close') : ')';
    const seps = (el.hasAttribute('separators') ? el.getAttribute('separators') : ',').replace(/\s+/g, '');
    const row = document.createElementNS(MML, 'mrow');
    const mo = (text, attr) => { const m = document.createElementNS(MML, 'mo'); m.textContent = text; m.setAttribute(attr, 'true'); return m; };
    if (open) row.appendChild(mo(open, 'fence'));
    const kids = [...el.children];
    kids.forEach((k, i) => {
      if (i && seps) row.appendChild(mo(seps[Math.min(i - 1, seps.length - 1)], 'separator'));
      row.appendChild(k);
    });
    if (close) row.appendChild(mo(close, 'fence'));
    el.replaceWith(row);
  });
  // menclose -> mrow with a class; the borders come from the stylesheet
  [...root.querySelectorAll('menclose')].reverse().forEach((el) => {
    const row = document.createElementNS(MML, 'mrow');
    const sides = new Set();
    (el.getAttribute('notation') || 'longdiv').split(/\s+/).forEach((n) => { (ENCLOSE[n] || '').split(' ').filter(Boolean).forEach((s) => sides.add(s)); });
    if (sides.size) row.setAttribute('class', [...sides].map((s) => 'qb-enc-' + s).join(' '));
    while (el.firstChild) row.appendChild(el.firstChild);
    el.replaceWith(row);
  });
}

// ───────── cleaning the scraped html ─────────
const DROP = 'script, style, iframe, object, embed, link, meta, base, form, input, button, textarea, select, svg, audio, video, source, noscript, template';
const JUNK = /printed for https?:|join pirateib|pirateib discord/i;

export function cleanContent(root, eager = false) {
  root.querySelectorAll(DROP).forEach((el) => el.remove());
  root.querySelectorAll('*').forEach((el) => {
    if (el.namespaceURI === MML) { // keep presentation attributes only; no links or handlers inside maths
      for (const a of [...el.attributes]) if (/^(on.*|href|src|style|xlink:href)$/i.test(a.name)) el.removeAttribute(a.name);
      return;
    }
    const align = /text-align\s*:\s*(left|right|center|justify)/i.exec(el.getAttribute('style') || '');
    for (const a of [...el.attributes]) {
      const n = a.name.toLowerCase();
      if (n === 'class') {
        const keep = a.value.split(/\s+/).filter((c) => c.startsWith('qb-'));
        if (keep.length) el.setAttribute('class', keep.join(' ')); else el.removeAttribute('class');
      } else if (!['src', 'alt', 'width', 'height', 'href', 'colspan', 'rowspan', 'title', 'start', 'lang'].includes(n)) el.removeAttribute(a.name);
    }
    if (align) el.style.textAlign = align[1].toLowerCase(); // set through the CSSOM, which the CSP allows
    if (el.localName === 'img') {
      const src = el.getAttribute('src') || '';
      if (!src.startsWith('/api/qb/img/')) { el.remove(); return; } // never fetch anything from elsewhere
      if (!eager) el.setAttribute('loading', 'lazy'); // printed papers load every picture at once
      el.setAttribute('decoding', 'async');
      if (!el.hasAttribute('alt')) el.setAttribute('alt', 'Diagram');
    } else if (el.localName === 'a') {
      const href = el.getAttribute('href') || '';
      if (/^https?:\/\//i.test(href)) { el.setAttribute('target', '_blank'); el.setAttribute('rel', 'noopener noreferrer'); } else el.removeAttribute('href');
    } else if (el.hasAttribute('href') || el.hasAttribute('src')) { el.removeAttribute('href'); el.removeAttribute('src'); }
  });
  // wide tables scroll sideways inside their own box instead of widening the page
  root.querySelectorAll('table').forEach((t) => { const w = document.createElement('div'); w.className = 'qb-table'; t.replaceWith(w); w.appendChild(t); });
  // site footers and licence lines that came along with the scrape
  [...root.querySelectorAll('p, div, span, a, li, td')].reverse().forEach((el) => {
    const t = el.textContent || '';
    if (t.length < 240 && JUNK.test(t) && !el.querySelector('math')) el.remove();
  });
}

// ───────── TeX in text ─────────
const TEX_BASE = String.raw`\\\(([\s\S]+?)\\\)|\\\[([\s\S]+?)\\\]|\$\$([\s\S]+?)\$\$`;
// Dojo writes inline maths as $...$. Pandoc's rule keeps prices safe: no space just inside the dollars, no digit right after the closing one.
const TEX_DOJO = String.raw`|(?<![\\$])\$(?![\s$])((?:\\.|[^$\\])+?)(?<![\s\\])\$(?![\d$])`;

function placeholders(root, dojo) {
  let re;
  try { re = new RegExp(TEX_BASE + (dojo ? TEX_DOJO : ''), 'g'); } catch (e) { re = new RegExp(TEX_BASE, 'g'); } // very old browsers lack lookbehind
  const skip = (n) => { for (let p = n.parentNode; p && p !== root; p = p.parentNode) if (p.nodeType === 1 && (p.namespaceURI === MML || /^(code|pre|script|style)$/i.test(p.localName) || p.classList.contains('qb-tex'))) return true; return false; };
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  for (let n = w.nextNode(); n; n = w.nextNode()) if (n.nodeValue.includes('\\') || (dojo && n.nodeValue.includes('$'))) nodes.push(n);
  const found = [];
  nodes.forEach((n) => {
    if (skip(n)) return;
    const text = n.nodeValue;
    re.lastIndex = 0;
    let m, last = 0, frag = null;
    while ((m = re.exec(text))) {
      const tex = (m[1] ?? m[2] ?? m[3] ?? m[4] ?? '').trim();
      if (!tex) continue;
      frag = frag || document.createDocumentFragment();
      if (m.index > last) frag.appendChild(document.createTextNode(text.slice(last, m.index)));
      const span = document.createElement('span');
      span.className = 'qb-tex qb-tex-wait';
      span.dataset.tex = tex;
      if (m[2] !== undefined || m[3] !== undefined) span.dataset.display = '1';
      span.textContent = m[0];
      frag.appendChild(span);
      found.push(span);
      last = m.index + m[0].length;
    }
    if (frag) {
      if (last < text.length) frag.appendChild(document.createTextNode(text.slice(last)));
      n.replaceWith(frag);
    }
  });
  return found;
}

let runId = 0;
/** Put cleaned question html into `el`. Safe to call again with new html: earlier async work for this element is dropped. */
export function setContent(el, htmlString, { dojo = false, eager = false } = {}) {
  const mine = String(++runId);
  el.dataset.qbRun = mine;
  const tpl = document.createElement('template');
  tpl.innerHTML = htmlString || '';
  cleanContent(tpl.content, eager);
  fixMath(tpl.content);
  const waiting = placeholders(tpl.content, dojo);
  el.replaceChildren(tpl.content);
  if (!waiting.length) return;
  waiting.forEach(async (span) => {
    let mml = null;
    try { mml = await texToMathML(span.dataset.tex, !!span.dataset.display); } catch (e) { mml = null; }
    if (el.dataset.qbRun !== mine || !span.isConnected) return; // content changed meanwhile
    span.classList.remove('qb-tex-wait');
    if (mml) {
      const box = document.createElement('div');
      box.innerHTML = mml;
      fixMath(box);
      span.replaceChildren(...box.childNodes);
      if (span.dataset.display) span.classList.add('qb-tex-block');
    } else {
      span.classList.add('qb-tex-bad'); // keep the source visible
      span.setAttribute('title', 'This formula could not be drawn');
    }
  });
}
