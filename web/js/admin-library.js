// Admin: fix how library files are classified, hide files from everyone, and choose each class's textbook.
// Corrections are stored as overrides on the server and survive drive re-scans.
import { html, useState, api, toast, attempt, useLoad, Icon, Modal, Spinner, ErrorBox, kindLabel, plural } from './core.js';

const API = '/api/admin/library';
const CORE = ['tok', 'ee', 'cas'];
const subjectName = (meta, key) => (key && (meta.subjects.find((s) => s.key === key) || {}).name) || key || 'none';

function EditFile({ r, meta, onClose, onSaved }) {
  const ov = r.override || {};
  const [f, setF] = useState({ subject: ov.subject || '', level: ov.level || '', kind: ov.kind || '', topic_code: ov.topic_code || '', hidden: r.hidden, note: r.note || '' });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const base = f.subject || r.subject;
  const topics = ((meta.subjects.find((s) => s.key === base) || {}).topics) || [];
  const changed = f.subject || f.level || f.kind || f.topic_code || f.hidden;
  const save = async () => {
    setBusy(true);
    const body = { path: r.path, subject: f.subject || null, level: f.level || null, kind: f.kind || null, topic_code: f.topic_code || null, hidden: f.hidden, note: f.note.trim() || null };
    const res = await attempt(() => api(`${API}/override`, { method: 'PUT', body }));
    setBusy(false);
    if (res) { toast('Saved. It stays after the next library scan.'); onSaved(); onClose(); }
  };
  const undo = async () => {
    if (!confirm('Undo all changes to this file and go back to how it was classified?')) return;
    setBusy(true);
    const res = await attempt(() => api(`${API}/override?path=${encodeURIComponent(r.path)}`, { method: 'DELETE' }));
    setBusy(false);
    if (res) { toast('Back to the original classification.'); onSaved(); onClose(); }
  };
  const keep = (label) => html`<option value="">Don't change${label ? ` (${label})` : ''}</option>`;
  return html`<${Modal} title="Fix a library file" onClose=${onClose}
      footer=${html`${r.overridden ? html`<button class="btn danger" disabled=${busy} onClick=${undo}>Undo changes</button>` : null}<span class="grow"></span>
        <button class="btn" onClick=${onClose}>Cancel</button><button class="btn primary" disabled=${busy || !changed} onClick=${save}>Save</button>`}>
    <div><strong>${r.title}</strong><div class="muted small">${r.path}</div></div>
    <div class="hint">Now: subject ${subjectName(meta, r.subject)}, level ${r.level || 'none'}, ${kindLabel(r.kind)}${r.topic_code ? ', topic ' + r.topic_code : ''}.
      Leave a field as "Don't change" to use what the scanner decides.</div>
    <div class="row wrap">
      <div class="field grow"><label for="lf-sub">Subject</label><select id="lf-sub" class="input" value=${f.subject} onChange=${(e) => setF({ ...f, subject: e.target.value, topic_code: '' })}>
        ${keep('')}${meta.subjects.map((s) => html`<option value=${s.key} key=${s.key}>${s.name}</option>`)}</select></div>
      <div class="field"><label for="lf-lvl">Level</label><select id="lf-lvl" class="input" value=${f.level} onChange=${set('level')}>
        ${keep('')}${meta.levels.map((l) => html`<option value=${l} key=${l}>${l === 'HLSL' ? 'HL and SL' : l}</option>`)}</select></div>
    </div>
    <div class="row wrap">
      <div class="field grow"><label for="lf-kind">Kind</label><select id="lf-kind" class="input" value=${f.kind} onChange=${set('kind')}>
        ${keep('')}${meta.kinds.map((k) => html`<option value=${k} key=${k}>${kindLabel(k)}</option>`)}</select></div>
      <div class="field grow"><label for="lf-topic">Syllabus topic</label><select id="lf-topic" class="input" value=${f.topic_code} onChange=${set('topic_code')} disabled=${!topics.length}>
        ${keep('')}${topics.map((t) => html`<option value=${t.code} key=${t.code}>${t.code} ${t.name}</option>`)}</select>
        ${!base ? html`<div class="hint">Pick a subject to choose a topic.</div>` : null}</div>
    </div>
    <label class="row small"><input type="checkbox" checked=${f.hidden} onChange=${(e) => setF({ ...f, hidden: e.target.checked })} /> <b>Hide from everyone</b> (students and admins no longer see it in the library, search, topics or downloads)</label>
    <div class="field"><label for="lf-note">Note (only admins see it)</label><input id="lf-note" class="input" maxlength="300" placeholder="Why this was changed" value=${f.note} onInput=${set('note')} /></div>
  <//>`;
}

function Finder({ meta, onChanged }) {
  const [form, setForm] = useState({ q: '', subject: '', kind: '', hidden: '' });
  const [applied, setApplied] = useState(form);
  const [edit, setEdit] = useState(null);
  const qs = new URLSearchParams(Object.entries(applied).filter(([, v]) => v !== '')).toString();
  const { data, error, reload } = useLoad(() => api(`${API}/search?${qs}`), [qs]);
  const set = (k) => (e) => { const next = { ...form, [k]: e.target.value }; setForm(next); if (k !== 'q') setApplied(next); };
  const go = (e) => { e.preventDefault(); setApplied(form); };
  const saved = () => { reload(); onChanged(); };
  return html`<div class="card stack">
    <div class="card-title"><${Icon} name="search" /><h2 class="grow">Find and fix files</h2></div>
    <form class="row wrap" onSubmit=${go}>
      <input class="input grow" type="search" aria-label="Search by title or path" placeholder="Title or path, e.g. biology course companion" value=${form.q} onInput=${set('q')} />
      <select class="input" aria-label="Subject" value=${form.subject} onChange=${set('subject')}><option value="">Any subject</option><option value="none">No subject</option>
        ${meta.subjects.map((s) => html`<option value=${s.key} key=${s.key}>${s.name}</option>`)}</select>
      <select class="input" aria-label="Kind" value=${form.kind} onChange=${set('kind')}><option value="">Any kind</option>${meta.kinds.map((k) => html`<option value=${k} key=${k}>${kindLabel(k)}</option>`)}</select>
      <select class="input" aria-label="Hidden" value=${form.hidden} onChange=${set('hidden')}><option value="">Hidden or not</option><option value="true">Hidden only</option><option value="false">Not hidden</option></select>
      <button class="btn primary" type="submit">Search</button>
    </form>
    ${error ? html`<${ErrorBox} error=${error} retry=${reload} />` : !data ? html`<${Spinner} label="Searching" />` : html`
      <div class="scroll-x"><table class="tbl"><thead><tr><th>File</th><th>Subject</th><th>Level</th><th>Kind</th><th>Topic</th><th></th><th></th></tr></thead><tbody>
        ${data.results.map((r) => html`<tr key=${r.id}>
          <td><strong>${r.title}</strong><div class="muted small">${r.path}</div></td>
          <td>${subjectName(meta, r.subject)}</td><td>${r.level || ''}</td><td>${kindLabel(r.kind)}</td><td>${r.topic_code || ''}</td>
          <td>${r.hidden ? html`<span class="chip danger">Hidden</span> ` : null}${r.overridden ? html`<span class="chip info">Changed</span>` : null}</td>
          <td><button class="btn sm" onClick=${() => setEdit(r)}>Edit</button></td></tr>`)}</tbody></table></div>
      ${!data.results.length ? html`<div class="empty"><h3>No files match</h3></div>` : data.results.length >= data.limit ? html`<div class="hint">Showing the first ${data.limit}. Narrow the search to see others.</div>` : null}`}
    ${edit ? html`<${EditFile} r=${edit} meta=${meta} onClose=${() => setEdit(null)} onSaved=${saved} />` : null}
  </div>`;
}

function Overrides({ meta, version, onChanged }) {
  const { data, error, reload } = useLoad(() => api(`${API}/overrides`), [version]);
  const undo = async (o) => {
    if (!confirm(`Undo the changes to "${o.title || o.path}"?`)) return;
    if (await attempt(() => api(`${API}/override?path=${encodeURIComponent(o.path)}`, { method: 'DELETE' }))) { toast('Back to the original classification.'); reload(); onChanged(); }
  };
  const show = (k, v) => (k === 'subject' ? subjectName(meta, v) : k === 'kind' ? kindLabel(v) : v);
  return html`<div class="card stack">
    <div class="card-title"><${Icon} name="settings" /><h2 class="grow">Changes made so far</h2>${data ? html`<span class="muted small">${plural(data.overrides.length, 'file')}</span>` : null}</div>
    ${error ? html`<${ErrorBox} error=${error} retry=${reload} />` : !data ? html`<${Spinner} />` : !data.overrides.length ? html`<div class="empty"><p class="muted">Nothing changed yet. Files are classified by the scanner.</p></div>` : html`
      <div class="scroll-x"><table class="tbl"><thead><tr><th>File</th><th>What was changed</th><th>Note</th><th></th></tr></thead><tbody>
        ${data.overrides.map((o) => html`<tr key=${o.path}>
          <td><strong>${o.title || o.path}</strong><div class="muted small">${o.path}</div>${o.missing ? html`<div class="small"><span class="chip warn">No longer on the drive</span></div>` : null}</td>
          <td>${o.hidden ? html`<span class="chip danger">Hidden from everyone</span> ` : null}
            ${meta && ['subject', 'level', 'kind', 'topic_code'].filter((k) => o.override[k]).map((k) => html`<span class="chip" key=${k}>${k === 'topic_code' ? 'topic' : k}: ${o.original ? show(k, o.original[k]) || 'none' : '?'} → ${show(k, o.override[k])}</span> `)}</td>
          <td class="small">${o.note || ''}</td>
          <td><button class="btn sm" onClick=${() => undo(o)}>Undo</button></td></tr>`)}</tbody></table></div>`}
  </div>`;
}

function ClassBooks({ meta }) {
  const { data, error, reload } = useLoad(() => api(`${API}/class-books`), []);
  const subjects = meta.subjects.filter((s) => !CORE.includes(s.key) && !s.key.includes(':') && s.levels.some((l) => l === 'HL' || l === 'SL'));
  const [pick, setPick] = useState({ subject: '', level: 'HL', path: '' });
  const [cands, setCands] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = async (subject, level) => {
    setCands(null);
    if (!subject) return setPick({ subject, level, path: '' });
    const res = await attempt(() => api(`${API}/textbooks?subject=${encodeURIComponent(subject)}&level=${level}`));
    if (res) { setCands(res); setPick({ subject, level, path: res.current ? res.current.path : '' }); }
  };
  const levels = ((subjects.find((s) => s.key === pick.subject) || {}).levels || ['HL', 'SL']).filter((l) => l === 'HL' || l === 'SL');
  const save = async () => {
    setBusy(true);
    const res = await attempt(() => api(`${API}/class-book`, { method: 'PUT', body: pick }));
    setBusy(false);
    if (res) { toast('Class textbook saved. New students get it by default.'); reload(); load(pick.subject, pick.level); }
  };
  const remove = async (subject, level) => {
    if (!confirm('Remove the class textbook? Students who already chose it keep it.')) return;
    if (await attempt(() => api(`${API}/class-book?subject=${encodeURIComponent(subject)}&level=${level}`, { method: 'DELETE' }))) { reload(); if (subject === pick.subject && level === pick.level) load(subject, level); }
  };
  return html`<div class="card stack">
    <div class="card-title"><${Icon} name="book" /><h2 class="grow">Class textbooks</h2></div>
    <div class="hint">The class textbook is listed first when students choose a book, and is picked for them when they add a subject without choosing one. Students who already chose a book keep theirs.</div>
    ${error ? html`<${ErrorBox} error=${error} retry=${reload} />` : !data ? html`<${Spinner} />` : data.class_books.length ? html`
      <div class="scroll-x"><table class="tbl"><thead><tr><th>Subject</th><th>Level</th><th>Textbook</th><th></th></tr></thead><tbody>
        ${data.class_books.map((c) => html`<tr key=${c.subject + c.level}><td>${subjectName(meta, c.subject)}</td><td>${c.level}</td><td>${c.title || html`<span class="muted">${c.path} (not on the drive)</span>`}</td>
          <td class="row"><button class="btn sm" onClick=${() => { load(c.subject, c.level); }}>Change</button><button class="btn sm" onClick=${() => remove(c.subject, c.level)}>Remove</button></td></tr>`)}</tbody></table></div>`
      : html`<p class="muted small">No class textbooks set.</p>`}
    <div class="row wrap">
      <div class="field grow"><label for="cb-sub">Subject</label><select id="cb-sub" class="input" value=${pick.subject} onChange=${(e) => load(e.target.value, pick.level)}>
        <option value="">Choose a subject</option>${subjects.map((s) => html`<option value=${s.key} key=${s.key}>${s.name}</option>`)}</select></div>
      <div class="field"><label for="cb-lvl">Level</label><select id="cb-lvl" class="input" value=${pick.level} onChange=${(e) => load(pick.subject, e.target.value)}>
        ${levels.map((l) => html`<option value=${l} key=${l}>${l}</option>`)}</select></div>
    </div>
    ${pick.subject && !cands ? html`<${Spinner} label="Finding textbooks" />` : null}
    ${cands ? html`<div class="stack tight">
      <div class="small">${cands.current ? html`Current: <strong>${cands.current.title}</strong>` : 'No class textbook set for this subject and level.'}</div>
      ${cands.textbooks.length ? html`<div class="field"><label for="cb-book">Textbook</label><select id="cb-book" class="input" value=${pick.path} onChange=${(e) => setPick({ ...pick, path: e.target.value })}>
        <option value="">Choose a textbook</option>${cands.textbooks.map((b) => html`<option value=${b.path} key=${b.id}>${b.title}${b.year ? ` (${b.year})` : ''}${b.publisher ? `, ${b.publisher}` : ''}${b.class ? ' — current' : ''}</option>`)}</select></div>
        <div class="row"><button class="btn primary" disabled=${busy || !pick.path || (cands.current && cands.current.path === pick.path)} onClick=${save}>Set as class textbook</button></div>`
        : html`<div class="hint">No textbooks for this subject and level are on the drive.</div>`}
    </div>` : null}
  </div>`;
}

export function AdminLibrary() {
  const { data: meta, error, reload } = useLoad(() => api(`${API}/subjects`), []);
  const [version, setVersion] = useState(0);
  if (error) return html`<${ErrorBox} error=${error} retry=${reload} />`;
  if (!meta) return html`<${Spinner} label="Loading library tools" />`;
  return html`<div class="stack">
    <${Finder} meta=${meta} onChanged=${() => setVersion(version + 1)} />
    <${Overrides} meta=${meta} version=${version} onChanged=${() => setVersion(version + 1)} />
    <${ClassBooks} meta=${meta} />
  </div>`;
}
