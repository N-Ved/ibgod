// Admin: the school key dates every student gets (built-in list plus what admins add, change or delete here).
import { html, useState, useMemo, api, toast, attempt, useLoad, Icon, Modal, Spinner, ErrorBox, fmtDate, plural } from './core.js';

const KINDS = { test: 'Test', deadline: 'Deadline', exam: 'Exam paper' };
const PREP = { test: 90, deadline: 120, exam: 0 };
const ORIGIN = (d) => (d.deleted ? 'Deleted' : d.custom ? 'Added' : d.edited ? 'Edited' : 'Built-in');

function SubjectPicker({ subjects, value, onChange }) {
  const [q, setQ] = useState('');
  const by = (k) => subjects.find((s) => s.key === k);
  const shown = subjects.filter((s) => !q || s.name.toLowerCase().includes(q.toLowerCase()));
  const toggle = (k) => onChange(value.includes(k) ? value.filter((x) => x !== k) : [...value, k]);
  return html`<div class="stack tight">
    <div class="wrap">${value.map((k) => html`<button type="button" class="chip" key=${k} title="Remove" onClick=${() => toggle(k)}>${by(k) ? by(k).name : k} ×</button>`)}</div>
    <input class="input" type="search" placeholder="Search subjects" aria-label="Search subjects" value=${q} onInput=${(e) => setQ(e.target.value)} />
    <div class="scroll-x" style=${{ maxHeight: '160px', overflowY: 'auto' }}>${shown.map((s) => html`<label class="row" key=${s.key} style=${{ gap: '8px', padding: '2px 0' }}>
      <input type="checkbox" checked=${value.includes(s.key)} onChange=${() => toggle(s.key)} /> <span>${s.name}</span> <span class="muted small">${s.levels.join('/')}</span></label>`)}</div>
  </div>`;
}

function TopicPicker({ subject, value, onChange }) {
  const set = new Set(value || []);
  const toggle = (c) => { set.has(c) ? set.delete(c) : set.add(c); onChange([...set]); };
  return html`<details><summary class="small">${subject.name}: ${set.size ? plural(set.size, 'topic') : 'no topics'} (optional)</summary>
    <div style=${{ maxHeight: '180px', overflowY: 'auto' }}>${subject.topics.map((t) => html`<label class="row" key=${t.code} style=${{ gap: '8px', padding: '1px 0' }}>
      <input type="checkbox" checked=${set.has(t.code)} onChange=${() => toggle(t.code)} /> <span class="small"><b>${t.code}</b> ${t.name}</span></label>`)}</div></details>`;
}

function DateEditor({ d, subjects, today, onClose, onDone }) {
  const isNew = !d.id;
  const [f, setF] = useState({ date: d.date || today, kind: d.kind || 'test', title: d.title || '', note: d.note || '', prep: d.prep ?? PREP[d.kind || 'test'],
    everyone: isNew ? false : !d.subjects, subjects: d.subjects || [], levels: d.levels && d.levels.length === 1 ? d.levels[0] : 'both', topics: d.topics || {} });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const setKind = (e) => { const kind = e.target.value; setF({ ...f, kind, prep: isNew && f.prep === PREP[f.kind] ? PREP[kind] : f.prep }); };
  const setSubjects = (v) => setF({ ...f, subjects: v, topics: Object.fromEntries(Object.entries(f.topics).filter(([k]) => v.includes(k))) });
  const valid = f.title.trim() && f.date && (f.everyone || f.subjects.length);
  const run = async (fn, msg) => {
    setBusy(true);
    const res = await attempt(fn);
    setBusy(false);
    if (res) { onDone(res.dates); toast(`${msg} ${plural(res.updated, 'student')} updated.`); onClose(); }
  };
  const save = () => run(() => api(isNew ? '/api/admin/dates' : `/api/admin/dates/${encodeURIComponent(d.id)}`, { method: isNew ? 'POST' : 'PATCH', body: {
    date: f.date, kind: f.kind, title: f.title.trim(), note: f.note.trim() || null, prep: Math.max(0, Number(f.prep) || 0),
    subjects: f.everyone ? null : f.subjects, levels: f.everyone || f.levels === 'both' ? null : [f.levels],
    topics: f.everyone ? null : Object.fromEntries(Object.entries(f.topics).filter(([, v]) => v.length)) } }), isNew ? 'Added.' : 'Saved.');
  const remove = () => {
    const lose = d.following, keep = d.students - d.following;
    if (!confirm(`Delete "${d.title}"? ${plural(lose, 'student')} lose${lose === 1 ? 's' : ''} it now${keep ? ` (${plural(keep, 'student')} who edited their copy keep it)` : ''}.${d.custom ? ' This cannot be undone.' : ' You can bring it back with Reset to built-in.'}`)) return;
    run(() => api(`/api/admin/dates/${encodeURIComponent(d.id)}`, { method: 'DELETE' }), 'Deleted.');
  };
  const reset = () => {
    if (!confirm(`Reset "${d.title}" to the built-in version? Your changes to it are dropped${d.deleted ? ' and it comes back for students' : ''}.`)) return;
    run(() => api(`/api/admin/dates/${encodeURIComponent(d.id)}/reset`, { method: 'POST' }), 'Reset.');
  };
  const orig = d.original;
  return html`<${Modal} title=${isNew ? 'Add a key date' : d.deleted ? 'Deleted key date' : 'Edit key date'} wide=${true} onClose=${onClose}
      footer=${html`${!isNew && !d.deleted ? html`<button class="btn danger" disabled=${busy} onClick=${remove}>Delete</button>` : null}
        ${!isNew && !d.custom && (d.edited || d.deleted) ? html`<button class="btn" disabled=${busy} onClick=${reset}>Reset to built-in</button>` : null}<span class="grow"></span>
        <button class="btn" onClick=${onClose}>Cancel</button>${d.deleted ? null : html`<button class="btn primary" disabled=${busy || !valid} onClick=${save}>${isNew ? 'Add' : 'Save'}</button>`}`}>
    ${d.deleted ? html`<div class="banner"><${Icon} name="alert" /><div class="grow">This built-in date is deleted for everyone. Reset it to bring it back.</div></div>` : null}
    ${orig ? html`<div class="hint">Built-in version: ${fmtDate(orig.date, { year: true })}, ${KINDS[orig.kind]}, ${orig.title}.</div>` : null}
    <div class="hint">Everyone who matches gets this on their key dates right away. Individual orals (IOs) are booked per student: do not add them here.</div>
    <fieldset disabled=${busy || d.deleted} style=${{ border: 0, padding: 0, margin: 0 }} class="stack">
      <div class="row wrap">
        <div class="field grow"><label for="ad-kind">Type</label><select id="ad-kind" class="input" value=${f.kind} onChange=${setKind}>${Object.entries(KINDS).map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select></div>
        <div class="field grow"><label for="ad-date">Date</label><input id="ad-date" class="input" type="date" value=${f.date} onInput=${set('date')} /></div>
        <div class="field grow"><label for="ad-prep">Study minutes</label><input id="ad-prep" class="input" type="number" min="0" max="1200" step="15" value=${f.prep} onInput=${set('prep')} /></div>
      </div>
      <div class="field"><label for="ad-title">Title</label><input id="ad-title" class="input" maxlength="160" value=${f.title} onInput=${set('title')} /></div>
      <div class="field"><label for="ad-note">Note (optional)</label><input id="ad-note" class="input" maxlength="300" value=${f.note} onInput=${set('note')} /></div>
      <div class="field"><label>Who gets it</label>
        <div class="seg" role="group" aria-label="Who gets it"><button type="button" class=${f.everyone ? 'on' : ''} aria-pressed=${f.everyone} onClick=${() => setF({ ...f, everyone: true })}>Everyone</button>
          <button type="button" class=${f.everyone ? '' : 'on'} aria-pressed=${!f.everyone} onClick=${() => setF({ ...f, everyone: false })}>Chosen subjects</button></div></div>
      ${f.everyone ? null : html`<${SubjectPicker} subjects=${subjects} value=${f.subjects} onChange=${setSubjects} />
        <div class="field"><label>Level</label><div class="seg" role="group" aria-label="Level">${[['both', 'HL and SL'], ['HL', 'HL only'], ['SL', 'SL only']].map(([k, v]) =>
          html`<button type="button" class=${f.levels === k ? 'on' : ''} aria-pressed=${f.levels === k} onClick=${() => setF({ ...f, levels: k })}>${v}</button>`)}</div></div>
        ${f.subjects.map((k) => subjects.find((s) => s.key === k)).filter(Boolean).map((s) => html`<${TopicPicker} key=${s.key} subject=${s} value=${f.topics[s.key]} onChange=${(v) => setF({ ...f, topics: { ...f.topics, [s.key]: v } })} />`)}`}
    </fieldset>
  <//>`;
}

export function AdminDates() {
  const { data, error, reload } = useLoad(() => api('/api/admin/dates'), []);
  const [dates, setDates] = useState(null);
  const [kind, setKind] = useState('all');
  const [subject, setSubject] = useState('');
  const [q, setQ] = useState('');
  const [past, setPast] = useState(false);
  const [deleted, setDeleted] = useState(false);
  const [modal, setModal] = useState(null);
  const list = dates || (data && data.dates) || [];
  const names = useMemo(() => Object.fromEntries(((data && data.subjects) || []).map((s) => [s.key, s.short || s.name])), [data]);
  if (error) return html`<${ErrorBox} error=${error} retry=${reload} />`;
  if (!data) return html`<${Spinner} label="Loading key dates" />`;
  const needle = q.trim().toLowerCase();
  const shown = list.filter((d) => (kind === 'all' || d.kind === kind) && (past || d.date >= data.today) && (d.deleted ? deleted : true)
    && (!subject || !d.subjects || d.subjects.includes(subject))
    && (!needle || (d.title + ' ' + (d.note || '') + ' ' + (d.subjects || []).map((k) => names[k] || k).join(' ')).toLowerCase().includes(needle)));
  const nDeleted = list.filter((d) => d.deleted).length;
  const subjectText = (d) => { if (!d.subjects) return 'Everyone'; const n = d.subjects.map((k) => names[k] || k); return n.length > 3 ? n.slice(0, 3).join(', ') + ` +${n.length - 3}` : n.join(', '); };
  return html`<div class="stack">
    <div class="card stack">
      <div class="card-title"><${Icon} name="calendar" /><h2 class="grow">School key dates</h2><button class="btn sm primary" onClick=${() => setModal({})}><${Icon} name="plus" size=${16} /> Add date</button></div>
      <p class="small muted">The list every student gets, matched to their subjects and levels. Changes here reach every matching account at once and survive restarts. Students keep their own edits to a date.</p>
      <div class="row wrap">
        <div class="seg" role="group" aria-label="Type">${[['all', 'All'], ...Object.entries(KINDS)].map(([k, v]) => html`<button class=${kind === k ? 'on' : ''} aria-pressed=${kind === k} onClick=${() => setKind(k)}>${v}</button>`)}</div>
        <select class="input" aria-label="Subject" value=${subject} onChange=${(e) => setSubject(e.target.value)}><option value="">All subjects</option>${data.subjects.map((s) => html`<option value=${s.key}>${s.name}</option>`)}</select>
        <input class="input grow" type="search" placeholder="Search title, note or subject" aria-label="Search" value=${q} onInput=${(e) => setQ(e.target.value)} />
        <label class="row small" style=${{ gap: '6px' }}><input type="checkbox" checked=${past} onChange=${(e) => setPast(e.target.checked)} /> Include past</label>
        ${nDeleted ? html`<label class="row small" style=${{ gap: '6px' }}><input type="checkbox" checked=${deleted} onChange=${(e) => setDeleted(e.target.checked)} /> Show ${nDeleted} deleted</label>` : null}
      </div>
      ${shown.length ? html`<div class="scroll-x"><table class="tbl"><thead><tr><th>Date</th><th>Type</th><th>Subjects</th><th>Level</th><th>Title</th><th>Students</th><th>Source</th><th></th></tr></thead><tbody>
        ${shown.map((d) => html`<tr key=${d.id} style=${d.deleted ? { opacity: 0.55 } : null}>
          <td class="nowrap">${fmtDate(d.date, { year: true })}</td>
          <td><span class=${'chip ' + (d.kind === 'exam' ? 'danger' : 'warn')}>${KINDS[d.kind]}</span></td>
          <td>${subjectText(d)}</td>
          <td>${d.subjects ? (d.levels || ['HL', 'SL']).map((l) => html`<span class="chip" key=${l}>${l}</span> `) : null}</td>
          <td><strong>${d.title}</strong>${d.note ? html`<div class="muted small">${d.note}</div>` : null}</td>
          <td class="nowrap">${d.students}</td>
          <td><span class=${'chip ' + (d.custom ? 'ok' : d.edited ? 'info' : '')}>${ORIGIN(d)}</span></td>
          <td><button class="btn sm" onClick=${() => setModal(d)}>${d.deleted ? 'View' : 'Edit'}</button></td></tr>`)}</tbody></table></div>`
      : html`<div class="empty"><h3>No dates match</h3><div class="muted small">Change the filters, or include past dates.</div></div>`}
      <div class="muted small">${plural(shown.length, 'date')} shown of ${list.length}.</div>
    </div>
    ${modal ? html`<${DateEditor} d=${modal} subjects=${data.subjects} today=${data.today} onClose=${() => setModal(null)} onDone=${setDates} />` : null}
  </div>`;
}
