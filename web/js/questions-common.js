// Questions: shared helpers and small components used by every question page.
import { html, useState, useEffect, useRef, api, useLoad, store, Icon, Spinner, ErrorBox, subjectClass, toast, plural } from './core.js';
import { setContent } from './questions-math.js';

export const qb = (path, opts) => api('/api/qb' + path, opts);

// ───────── urls ─────────
/** Hash for a questions page. Lists (topics, sources) go in comma-joined: the router keeps one value per key. */
export function qhash(path, params = {}) {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '' || v === false) return;
    if (Array.isArray(v)) { if (v.length) p.set(k, v.join(',')); } else p.set(k, String(v));
  });
  const s = p.toString();
  return '#/questions' + (path ? '/' + path : '') + (s ? '?' + s : '');
}
export const qlink = (uid) => '#/questions/q/' + encodeURIComponent(uid);
export const csv = (v) => (v ? String(v).split(',').filter(Boolean) : []);
/** Query string for /api/qb/questions: list values become repeated keys. */
export function apiQuery(params) {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '' || v === false) return;
    if (Array.isArray(v)) v.forEach((x) => p.append(k, x)); else p.set(k, String(v));
  });
  return p.toString();
}

// ───────── cached lookups ─────────
let subjCache = null;
const names = {};
/** Readable subject name: from the item, the bank's subject list, the student's own subjects, never the raw key if avoidable. */
export function subjName(item) {
  const key = typeof item === 'string' ? item : item && item.subject;
  const own = ((store.get().me && store.get().me.subjects) || []).find((x) => x.subject === key);
  return (item && item.subject_name) || names[key] || (own && own.name) || String(key || '').replace(/[_@]/g, ' ').replace(/^./, (c) => c.toUpperCase());
}
export function loadSubjects() {
  if (!subjCache || Date.now() - subjCache.at > 60000) {
    const p = qb('/subjects').then((r) => { r.subjects.forEach((x) => { names[x.key] = x.name; }); return r; }).catch((e) => { subjCache = null; throw e; });
    subjCache = { at: Date.now(), p };
  }
  return subjCache.p;
}
export function useSubjects() { return useLoad(() => loadSubjects(), []); }

/** Wraps every questions page: nothing works until the bank has been built. */
export function Gate({ children }) {
  const { data, error, reload } = useLoad(() => qb('/status'), []);
  if (error) return html`<div class="page"><${ErrorBox} error=${error} retry=${reload} /></div>`;
  if (!data) return html`<div class="page"><${Spinner} label="Opening the question bank" /></div>`;
  if (!data.ready) return html`<div class="page">
    <div class="page-head"><div class="grow"><h1>Questions</h1><div class="sub">Exam questions by topic, with markschemes and self-marking.</div></div></div>
    <div class="empty"><h3>The question bank is not ready yet</h3><div>It is still being built from the library. Check back soon. The rest of IB God works as usual.</div></div>
  </div>`;
  return children;
}

// ───────── list context: what "previous" and "next" mean on a question page ─────────
let listCtx = null; // { uids (from position `start`), start, total, params (api query), back (hash), label }
export const getListCtx = () => listCtx;
export const setListCtx = (c) => { listCtx = c; };
export async function moreOfList() {
  const c = listCtx;
  const have = (c && c.start || 0) + (c ? c.uids.length : 0);
  if (!c || !c.params || have >= c.total) return false;
  const res = await qb('/questions?' + apiQuery({ ...c.params, offset: have, limit: 50 }));
  if (listCtx !== c || !res.items.length) return false;
  c.uids = [...c.uids, ...res.items.map((i) => i.uid)];
  return true;
}

// ───────── words ─────────
export const SOURCES = [['ibqb', 'IB past papers'], ['pestle', 'Mortar & Pestle practice'], ['dojo', 'RevisionDojo practice'], ['village', 'Revision Village practice']];
export const levelLabel = (l) => (l === 'SLHL' ? 'SL and HL' : l || '');
export const isDojo = (q) => /dojo|village/i.test((q && (q.source_label || q.source)) || '');
export function fmtSession(session, year) {
  if (!session && !year) return '';
  const m = /^([MN])(\d\d)$/.exec(session || '');
  if (m) return `${m[1] === 'M' ? 'May' : 'November'} ${year || 2000 + Number(m[2])}`;
  if (session && year && !String(session).includes(String(year))) return `${session} ${year}`;
  return String(session || year);
}
export function fmtClock(ms) {
  const neg = ms < 0; const s = Math.floor(Math.abs(ms) / 1000);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return (neg ? '+' : '') + (h ? `${h}:${String(m).padStart(2, '0')}` : String(m)) + ':' + String(r).padStart(2, '0');
}
export const marksLabel = (n) => plural(n, 'mark');
export const fmtWhen = (iso) => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' }); };

// ───────── content ─────────
/** Question, markscheme or report html. Preact never owns the children, so the maths pass can edit them freely. */
export function QContent({ html: src, dojo, eager, className = '' }) {
  const ref = useRef(null);
  useEffect(() => { if (ref.current) setContent(ref.current, src, { dojo, eager }); }, [src, dojo, eager]);
  return html`<div class=${'qb-content ' + className} ref=${ref}></div>`;
}

// ───────── small pieces ─────────
export function StatusChip({ status }) {
  if (status === 'right') return html`<span class="chip ok">Right</span>`;
  if (status === 'partial') return html`<span class="chip warn">Partly</span>`;
  if (status === 'wrong') return html`<span class="chip danger">Wrong</span>`;
  return null;
}
const STATUS_ICON = { right: 'check', partial: 'alert', wrong: 'x' };

/** One line in a list of questions. */
export function QRow({ item, href, onClick, showSubject }) {
  const meta = [showSubject ? subjName(item) : null, levelLabel(item.level), item.paper ? 'Paper ' + item.paper : null, item.marks ? marksLabel(item.marks) : null,
    fmtSession(item.session, item.year) || null].filter(Boolean).join(' · ');
  return html`<a class=${'res qb-row ' + subjectClass(item.subject)} href=${href || qlink(item.uid)} onClick=${onClick}>
    <span class=${'res-ico qb-st-' + (item.status || 'new')}><${Icon} name=${STATUS_ICON[item.status] || 'file'} size=${16} /></span>
    <span class="grow">
      <div class="res-t">${item.ref}${item.flagged ? html` <span class="qb-flag" title="Flagged"><${Icon} name="flag" size=${14} /></span>` : null}</div>
      <div class="res-s">${meta}${item.legacy ? html` · <span class="chip warn">older syllabus</span>` : null}${item.incomplete ? html` · <span class="chip warn" title="Some parts are missing from the source files">incomplete</span>` : null}</div>
      ${item.snippet ? html`<div class="res-s qb-snippet">${item.snippet}</div>` : null}
      ${item.topics && item.topics.length ? html`<div class="qb-chips">${item.topics.slice(0, 3).map((t) => html`<span class="chip" key=${t.code}>${t.code}${t.name ? ' ' + t.name : ''}</span>`)}${item.topics.length > 3 ? html`<span class="chip">+${item.topics.length - 3}</span>` : null}</div>` : null}
    </span>
    <${StatusChip} status=${item.status} />
  </a>`;
}

/** Marks to give yourself: 0..max as buttons, or Right / Wrong for one-mark and multiple-choice questions. */
export function ScorePick({ max, mcq, value, onPick, disabled }) {
  if (mcq || max <= 1) {
    return html`<div class="seg" role="group" aria-label="Was your answer right?">
      <button type="button" class=${value === max ? 'on' : ''} disabled=${disabled} onClick=${() => onPick(max)}>Right</button>
      <button type="button" class=${value === 0 ? 'on' : ''} disabled=${disabled} onClick=${() => onPick(0)}>Wrong</button></div>`;
  }
  if (max > 20) return html`<${BigScore} max=${max} value=${value} onPick=${onPick} disabled=${disabled} />`;
  return html`<div class="grade-pick" role="radiogroup" aria-label="Marks you gave yourself">${Array.from({ length: max + 1 }, (_, n) => html`<button type="button" role="radio" key=${n} aria-checked=${value === n}
    class=${value === n ? 'on' : ''} disabled=${disabled} onClick=${() => onPick(n)}>${n}</button>`)}</div>`;
}
function BigScore({ max, value, onPick, disabled }) {
  const [v, setV] = useState(value ?? '');
  return html`<div class="row">
    <input class="input" style=${{ width: '90px' }} type="number" min="0" max=${max} inputmode="numeric" aria-label=${`Marks out of ${max}`} value=${v} onInput=${(e) => setV(e.target.value)} />
    <span class="muted">out of ${max}</span>
    <button class="btn sm primary" disabled=${disabled || v === '' || Number(v) < 0 || Number(v) > max} onClick=${() => onPick(Math.round(Number(v)))}>Save</button></div>`;
}

// ───────── timer: counts real time, so a throttled background tab cannot make it drift ─────────
export function makeTimer(startNow = true) {
  let acc = 0, since = startNow ? Date.now() : null;
  return {
    ms: () => acc + (since !== null ? Date.now() - since : 0),
    running: () => since !== null,
    start() { if (since === null) since = Date.now(); },
    pause() { if (since !== null) { acc += Date.now() - since; since = null; } },
  };
}
export function useTimer(startNow = true) {
  const r = useRef(null);
  if (!r.current) r.current = makeTimer(startNow);
  return r.current;
}
/** Clock face. With a limit it counts down (and shows time over, never stopping on its own); without one it counts up. */
export function TimerView({ timer, limitMs, label }) {
  const [, tick] = useState(0);
  const warned = useRef(false);
  useEffect(() => { const id = setInterval(() => tick((t) => t + 1), 500); return () => clearInterval(id); }, []);
  const used = timer.ms();
  const left = limitMs ? limitMs - used : null;
  const low = limitMs && left <= limitMs * 0.1;
  useEffect(() => { if (low && left > 0 && !warned.current) { warned.current = true; toast('About 10% of your time is left.'); } }, [low]);
  const running = timer.running();
  return html`<div class=${'qb-timer' + (low ? ' low' : '') + (left !== null && left < 0 ? ' over' : '')} role="timer" aria-label=${label || 'Time'}>
    <${Icon} name="clock" size=${16} />
    <b class="tnum">${fmtClock(limitMs ? left : used)}</b>
    <span class="muted small">${limitMs ? (left < 0 ? 'over time' : 'left') : 'elapsed'}${running ? '' : ' (paused)'}</span>
    <button class="btn sm ghost" onClick=${() => { if (running) timer.pause(); else timer.start(); tick((t) => t + 1); }}>${running ? 'Pause' : 'Resume'}</button>
  </div>`;
}

// ───────── keyboard ─────────
/** Keys: { ArrowRight: fn, ' ': fn ... }. Ignored while typing, with a modifier held, or with a dialog open. */
export function useKeys(map) {
  const ref = useRef(map);
  ref.current = map;
  useEffect(() => {
    let swallowSpace = false;
    const typing = (t) => t && (/^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName) || t.isContentEditable);
    const down = (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || typing(e.target) || document.querySelector('.overlay')) return;
      const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
      const fn = ref.current[key];
      if (!fn) return;
      if (fn(e) === false) return;
      e.preventDefault();
      if (key === ' ') swallowSpace = true;
    };
    const up = (e) => { if (e.key === ' ' && swallowSpace) { swallowSpace = false; e.preventDefault(); } }; // a focused button must not click as well
    document.addEventListener('keydown', down);
    document.addEventListener('keyup', up);
    return () => { document.removeEventListener('keydown', down); document.removeEventListener('keyup', up); };
  }, []);
}

export function Paging({ offset, limit, total, onPage }) {
  if (total <= limit) return null;
  const from = offset + 1, to = Math.min(total, offset + limit);
  return html`<div class="row"><button class="btn sm" disabled=${offset <= 0} onClick=${() => onPage(Math.max(0, offset - limit))}><${Icon} name="left" size=${14} /> Previous</button>
    <span class="grow center muted small tnum">${from.toLocaleString()}–${to.toLocaleString()} of ${total.toLocaleString()}</span>
    <button class="btn sm" disabled=${to >= total} onClick=${() => onPage(offset + limit)}>Next <${Icon} name="right" size=${14} /></button></div>`;
}
