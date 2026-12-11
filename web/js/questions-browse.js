// Questions: browse and filter. Every filter lives in the page address, so a filtered list can be bookmarked or shared.
import { html, useState, useEffect, useRef, useMemo, api, useLoad, Icon, Modal, Spinner, ErrorBox, subjectClass, plural } from './core.js';
import { qb, qhash, csv, apiQuery, loadSubjects, setListCtx, QRow, Paging, SOURCES, levelLabel } from './questions-common.js';

const PAGE = 30;
const STATUS = [['', 'Any'], ['new', 'New'], ['wrong', 'Wrong'], ['right', 'Right'], ['flagged', 'Flagged']];
const SORTS = [['relevance', 'Best match'], ['newest', 'Newest'], ['oldest', 'Oldest'], ['marks', 'Most marks'], ['random', 'Random']];

function useMedia(q) {
  const [on, setOn] = useState(() => window.matchMedia(q).matches);
  useEffect(() => { const m = window.matchMedia(q); const f = () => setOn(m.matches); m.addEventListener('change', f); return () => m.removeEventListener('change', f); }, [q]);
  return on;
}

function fromQuery(query) {
  return { subject: query.subject || '', level: query.level === 'any' ? '' : query.level || '', paper: query.paper || '', topic: csv(query.topic), q: query.q || '', term: query.term || '',
    mmin: query.mmin || '', mmax: query.mmax || '', ymin: query.ymin || '', ymax: query.ymax || '', source: csv(query.source), scope: query.scope === 'all' ? 'all' : 'syllabus',
    status: query.status || '', sort: query.sort || '', seed: query.seed || '', offset: Number(query.offset) || 0 };
}
const sortOf = (f) => f.sort || (f.q.trim() ? 'relevance' : 'newest');
function toUrl(f) {
  return { subject: f.subject, level: f.level || 'any', paper: f.paper, topic: f.topic, q: f.q.trim(), term: f.term.trim(), mmin: f.mmin, mmax: f.mmax, ymin: f.ymin, ymax: f.ymax, source: f.source,
    scope: f.scope === 'all' ? 'all' : '', status: f.status, sort: f.sort, seed: f.sort === 'random' ? f.seed : '', offset: f.offset || '' };
}
function toApi(f) {
  const sort = sortOf(f);
  return { subject: f.subject, level: f.level, paper: f.paper, topic: f.topic, q: f.q.trim(), command_term: f.term.trim(), marks_min: f.mmin, marks_max: f.mmax, year_min: f.ymin, year_max: f.ymax,
    source: f.source, scope: f.scope, status: f.status, sort, seed: sort === 'random' ? f.seed : '' };
}

export function TopicPicker({ units, selected, onChange, untagged, onClose }) {
  const [sel, setSel] = useState(selected);
  const toggle = (c) => setSel(sel.includes(c) ? sel.filter((x) => x !== c) : [...sel, c]);
  const unit = (u, on) => { const codes = u.topics.map((t) => t.code); setSel(on ? [...new Set([...sel, ...codes])] : sel.filter((c) => !codes.includes(c))); };
  return html`<${Modal} title="Pick topics" wide onClose=${onClose}
      footer=${html`<button class="btn ghost" onClick=${() => setSel([])}>Clear</button><span class="grow"></span><button class="btn" onClick=${onClose}>Cancel</button>
        <button class="btn primary" onClick=${() => { onChange(sel); onClose(); }}>Show ${sel.length ? plural(sel.length, 'topic') : 'all topics'}</button>`}>
    ${units.map((u) => { const all = u.topics.length && u.topics.every((t) => sel.includes(t.code));
      return html`<div key=${u.code}>
        <div class="row"><h3 class="grow">${u.name}</h3><button class="btn sm ghost" onClick=${() => unit(u, !all)}>${all ? 'Unselect unit' : 'Select unit'}</button></div>
        ${u.topics.map((t) => html`<label class="topic" key=${t.code}>
          <input type="checkbox" checked=${sel.includes(t.code)} onChange=${() => toggle(t.code)} />
          <span class="grow"><span class="muted tnum">${t.code}</span> ${t.name.startsWith(t.code) ? t.name.slice(t.code.length).trim() : t.name}${t.hl_only ? html` <span class="chip">HL</span>` : null}</span>
          <span class="muted small tnum">${t.count.toLocaleString()}</span></label>`)}
      </div>`; })}
    ${untagged ? html`<div class="hint">${untagged.toLocaleString()} questions are not tagged with a topic. They show when no topic is picked.</div>` : null}
  <//>`;
}

function Filters({ f, set, subjects, topics, subj }) {
  const [picking, setPicking] = useState(false);
  const names = useMemo(() => Object.fromEntries(((topics && topics.units) || []).flatMap((u) => u.topics).map((t) => [t.code, t.name])), [topics]);
  const toggleSource = (k) => set({ source: f.source.includes(k) ? f.source.filter((x) => x !== k) : [...f.source, k] });
  const papers = (subj && subj.papers) || [];
  const num = (k, label, ph) => html`<div class="field grow"><label for=${'qf-' + k}>${label}</label><input id=${'qf-' + k} class="input" type="number" inputmode="numeric" min="0" placeholder=${ph} value=${f[k]} onInput=${(e) => set({ [k]: e.target.value.replace(/\D/g, '') })} /></div>`;
  return html`<div class="stack">
    <div class="field"><label for="qf-subject">Subject</label><select id="qf-subject" class="input" value=${f.subject} onChange=${(e) => set({ subject: e.target.value, topic: [], paper: '', level: '' }, true)}>
      ${subjects.some((s) => s.mine) ? html`<optgroup label="Your subjects">${subjects.filter((s) => s.mine).map((s) => html`<option value=${s.key}>${s.name}</option>`)}</optgroup>` : null}
      <optgroup label=${subjects.some((s) => s.mine) ? 'Other subjects' : 'Subjects'}>${subjects.filter((s) => !s.mine).map((s) => html`<option value=${s.key}>${s.name}</option>`)}</optgroup></select></div>
    <div class="row wrap">
      <div class="field"><span class="label" id="qf-level">Level</span><div class="seg" role="group" aria-labelledby="qf-level">${[['', 'Any'], ['SL', 'SL'], ['HL', 'HL']].map(([k, n]) => html`<button key=${k} class=${f.level === k ? 'on' : ''} onClick=${() => set({ level: k })}>${n}</button>`)}</div></div>
      <div class="field grow"><label for="qf-paper">Paper</label><select id="qf-paper" class="input" value=${f.paper} onChange=${(e) => set({ paper: e.target.value })}><option value="">Any paper</option>
        ${papers.map((p) => html`<option value=${p.paper}>${p.label || 'Paper ' + p.paper} (${p.count.toLocaleString()})</option>`)}</select></div>
    </div>
    <div class="field"><span class="label">Topics</span>
      <div class="row wrap">${f.topic.map((c) => html`<button key=${c} class="chip primary" onClick=${() => set({ topic: f.topic.filter((x) => x !== c) })} aria-label=${'Remove topic ' + c} title=${names[c] || ''}>${c} <${Icon} name="x" size=${12} /></button>`)}
        <button class="btn sm" disabled=${!topics} onClick=${() => setPicking(true)}><${Icon} name="plus" size=${14} /> ${f.topic.length ? 'Change topics' : 'Pick topics'}</button></div></div>
    <div class="field"><label for="qf-term">Command term</label><input id="qf-term" class="input" placeholder="e.g. explain, calculate" value=${f.term} onInput=${(e) => set({ term: e.target.value })} /></div>
    <div class="row wrap">${num('mmin', 'Marks from', '1')}${num('mmax', 'to', 'any')}</div>
    <div class="row wrap">${num('ymin', 'Year from', '2010')}${num('ymax', 'to', 'any')}</div>
    <div class="field"><span class="label" id="qf-source">Source</span><div class="row wrap" role="group" aria-labelledby="qf-source">${SOURCES.map(([k, n]) => html`<label class="switch small" key=${k}><input type="checkbox" checked=${f.source.includes(k)} onChange=${() => toggleSource(k)} /> ${n}</label>`)}</div>
      <div class="hint">Leave all unticked to include everything.</div></div>
    <div class="field"><span class="label" id="qf-status">My progress</span><div class="seg" role="group" aria-labelledby="qf-status">${STATUS.map(([k, n]) => html`<button key=${k} class=${f.status === k ? 'on' : ''} onClick=${() => set({ status: k })}>${n}</button>`)}</div></div>
    <label class="switch"><input type="checkbox" checked=${f.scope === 'syllabus'} onChange=${(e) => set({ scope: e.target.checked ? 'syllabus' : 'all' })} /> Only my syllabus</label>
    ${f.scope === 'all' ? html`<div class="hint">Includes questions from older syllabuses. Some topics may no longer be examined.</div>` : null}
    ${picking && topics ? html`<${TopicPicker} units=${topics.units} untagged=${topics.untagged} selected=${f.topic} onChange=${(t) => set({ topic: t })} onClose=${() => setPicking(false)} />` : null}
  </div>`;
}

export function Browse({ query }) {
  const subs = useLoad(() => loadSubjects(), []);
  const [f, setF] = useState(() => { const q0 = fromQuery(query); if (q0.sort === 'random' && !q0.seed) q0.seed = String(Math.floor(Math.random() * 1e6)); return q0; });
  const [sheet, setSheet] = useState(false);
  const small = useMedia('(max-width: 820px)');
  const [res, setRes] = useState(null); // { total, items }
  const [err, setErr] = useState(null);
  const [loading, setLoading] = useState(false);
  const subjects = subs.data ? subs.data.subjects : [];
  const subj = subjects.find((s) => s.key === f.subject);

  // No subject in the address: open the student's first subject. No level in it: use the level they study it at.
  useEffect(() => {
    if (!subs.data) return;
    setF((cur) => {
      let next = cur;
      if (!next.subject) { const first = subjects.find((s) => s.mine) || subjects[0]; if (!first) return cur; next = { ...next, subject: first.key }; }
      const s = subjects.find((x) => x.key === next.subject);
      if (query.level === undefined && s && s.mine && s.level && !next.level) next = { ...next, level: s.level };
      return next;
    });
  }, [subs.data]);
  const set = (patch, resetLevel) => setF((cur) => {
    const next = { ...cur, ...patch, offset: 'offset' in patch ? patch.offset : 0 };
    if (patch.sort === 'random' && !next.seed) next.seed = String(Math.floor(Math.random() * 1e6));
    if (resetLevel) { const s = subjects.find((x) => x.key === next.subject); next.level = (s && s.mine && s.level) || ''; }
    return next;
  });

  const topics = useLoad(() => (f.subject ? qb(`/subjects/${encodeURIComponent(f.subject)}/topics?` + apiQuery({ level: f.level })) : Promise.resolve(null)), [f.subject, f.level]);

  const apiParams = toApi(f);
  const key = JSON.stringify(apiParams) + '|' + f.offset;
  const first = useRef(true);
  useEffect(() => {
    history.replaceState(null, '', qhash('browse', toUrl(f))); // no hashchange, no scroll jump, no history spam
  }, [JSON.stringify(toUrl(f))]);
  useEffect(() => {
    if (!f.subject) return undefined;
    const ctl = new AbortController();
    setLoading(true); setErr(null);
    const t = setTimeout(() => {
      api('/api/qb/questions?' + apiQuery({ ...apiParams, offset: f.offset, limit: PAGE }), { signal: ctl.signal })
        .then((r) => { setRes(r); setLoading(false); setListCtx({ uids: r.items.map((i) => i.uid), start: f.offset, total: r.total, params: apiParams, back: qhash('browse', toUrl(f)), label: 'Back to the list' }); })
        .catch((e) => { if (e.name === 'AbortError') return; setErr(e); setLoading(false); });
    }, first.current ? 0 : 280);
    first.current = false;
    return () => { clearTimeout(t); ctl.abort(); };
  }, [key]);

  const active = (f.topic.length ? 1 : 0) + (f.paper ? 1 : 0) + (f.term.trim() ? 1 : 0) + (f.mmin || f.mmax ? 1 : 0) + (f.ymin || f.ymax ? 1 : 0) + (f.source.length ? 1 : 0) + (f.status ? 1 : 0) + (f.scope === 'all' ? 1 : 0) + (f.level && !(subj && subj.level === f.level) ? 1 : 0);
  const clear = () => setF({ ...fromQuery({ subject: f.subject, level: (subj && subj.mine && subj.level) || 'any' }), q: f.q });
  const filters = html`<${Filters} f=${f} set=${set} subjects=${subjects} topics=${topics.data} subj=${subj} />`;

  if (subs.error) return html`<div class="page"><${ErrorBox} error=${subs.error} retry=${subs.reload} /></div>`;
  return html`<div class=${'page ' + (f.subject ? subjectClass(f.subject) : '')}>
    <div class="page-head"><div class="grow"><a class="small" href="#/questions"><${Icon} name="left" size=${14} /> Questions</a><h1>${subj ? subj.name : 'Browse questions'}</h1>
      <div class="sub">${subj && subj.level ? `You study this at ${levelLabel(subj.level)}. ` : ''}Filter by topic, paper, marks and how you did before.</div></div>
      ${subj ? html`<a class="btn" href=${qhash('practice', { subject: f.subject, level: f.level, topic: f.topic, paper: f.paper })}><${Icon} name="play" size=${16} /> Practise these</a>` : null}</div>
    <div class=${small ? 'stack' : 'qb-browse'}>
      ${small ? null : html`<aside class="card qb-filters" aria-label="Filters"><div class="card-title"><h2 class="grow">Filters</h2>${active ? html`<button class="btn sm ghost" onClick=${clear}>Clear ${active}</button>` : null}</div>${filters}</aside>`}
      <div class="stack">
        <div class="card stack">
          <div class="row"><${Icon} name="search" /><input class="input grow" type="search" placeholder="Search the questions, e.g. Doppler or market failure" aria-label="Search questions" value=${f.q} onInput=${(e) => set({ q: e.target.value })} /></div>
          <div class="row wrap">
            <span class="grow small muted tnum" aria-live="polite">${res && !err ? `${res.total.toLocaleString()} ${res.total === 1 ? 'question' : 'questions'}` : ' '}${loading ? html` <span class="spinner"></span>` : ''}</span>
            ${small ? html`<button class="btn sm" onClick=${() => setSheet(true)}><${Icon} name="grid" size=${14} /> Filters${active ? ` (${active})` : ''}</button>` : null}
            <select class="input" style=${{ width: 'auto' }} aria-label="Sort by" value=${sortOf(f)} onChange=${(e) => set({ sort: e.target.value })}>${SORTS.filter(([k]) => k !== 'relevance' || f.q.trim()).map(([k, n]) => html`<option value=${k}>${n}</option>`)}</select>
          </div>
        </div>
        ${err ? html`<${ErrorBox} error=${err} retry=${() => setF({ ...f })} />`
          : !res ? html`<${Spinner} label="Finding questions" />`
          : !res.items.length ? html`<div class="empty"><h3>No questions match</h3><div>Try fewer filters${f.scope === 'syllabus' ? ', or switch off "Only my syllabus"' : ''}.</div>${active ? html`<p><button class="btn" onClick=${clear}>Clear filters</button></p>` : null}</div>`
          : html`<div class=${'res-list' + (loading ? ' qb-dim' : '')}>${res.items.map((it) => html`<${QRow} key=${it.uid} item=${it} />`)}</div>
            <${Paging} offset=${f.offset} limit=${PAGE} total=${res.total} onPage=${(o) => { set({ offset: o }); window.scrollTo(0, 0); }} />`}
      </div>
    </div>
    ${sheet ? html`<${Modal} title="Filters" onClose=${() => setSheet(false)} footer=${html`${active ? html`<button class="btn ghost" onClick=${clear}>Clear ${active}</button>` : null}<span class="grow"></span><button class="btn primary" onClick=${() => setSheet(false)}>Show ${res ? res.total.toLocaleString() : ''} questions</button>`}>${filters}<//>` : null}
  </div>`;
}
