// Key dates: school tests, coursework deadlines and final exam papers. Tests and deadlines get preparation time in the plan;
// exam papers set when each subject's revision ends.
import { html, useState, api, store, toast, attempt, useStore, useLoad, Icon, Modal, Spinner, ErrorBox, fmtDate, fmtMin, daysBetween, plural } from './core.js';
import { replanNow } from './today.js';

export const EVENT_KIND = { test: 'Test', deadline: 'Deadline', exam: 'Exam paper', event: 'Other' };
const PREP_DEFAULT = { test: 90, deadline: 120, exam: 0, event: 0 };
const PREP_HINT = {
  test: 'Spread over the days before the test as short retrieval sessions.',
  deadline: 'Spread over the two weeks before it as coursework blocks.',
  exam: 'Exam papers get no extra sessions: the subject\'s revision runs up to the day before its first paper.',
  event: 'Shown on your plan only. Set study time to 0 if nothing is needed.',
};

export function EventChip({ ev, withSubject = true }) {
  const tone = ev.kind === 'exam' ? 'danger' : ev.kind === 'event' ? '' : 'warn';
  return html`<a class=${'chip event ' + tone} href=${'#/dates?focus=' + ev.id} title=${ev.note || ''}>
    ${EVENT_KIND[ev.kind]}: ${withSubject && ev.subject_name ? ev.subject_name + ', ' : ''}${ev.title}</a>`;
}

function TopicLinks({ ev }) {
  if (!ev.topics || !ev.topics.length) return null;
  return html`<div class="muted small">Topics: ${ev.topics.map((t, i) => html`${i ? ', ' : ''}<a href=${'#/subjects/' + encodeURIComponent(ev.subject)} onClick=${(e) => e.stopPropagation()}>${t.code} ${t.name}</a>`)}</div>`;
}

function EventEditor({ ev, onClose, onSaved }) {
  const { me } = useStore();
  const isNew = !ev.id;
  const [form, setForm] = useState({ date: ev.date || me.today, kind: ev.kind || 'test', subject: ev.subject || '', title: ev.title || '', note: ev.note || '',
    prep: ev.prep_minutes ?? PREP_DEFAULT[ev.kind || 'test'] });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const setKind = (e) => { const kind = e.target.value; setForm({ ...form, kind, prep: isNew ? PREP_DEFAULT[kind] : form.prep }); };
  const save = async () => {
    setBusy(true);
    const body = { date: form.date, kind: form.kind, title: form.title.trim(), note: form.note.trim() || null, prep_minutes: Math.max(0, Number(form.prep) || 0) };
    if (form.subject) body.subject = form.subject; else if (!isNew) body.clear_subject = true;
    const res = await attempt(() => api(isNew ? '/api/events' : `/api/events/${ev.id}`, { method: isNew ? 'POST' : 'PATCH', body }));
    setBusy(false);
    if (res) {
      store.set({ issueCount: res.issues.length });
      if (res.replan_suggested) toast('Saved. Re-plan to fit it into your schedule.', { action: { label: 'Re-plan', run: () => replanNow(true) } });
      onSaved(); onClose();
    }
  };
  const remove = async () => {
    if (!confirm('Delete this date? Planned preparation for it is removed too.')) return;
    setBusy(true);
    const res = await attempt(() => api(`/api/events/${ev.id}`, { method: 'DELETE' }));
    setBusy(false);
    if (res) { store.set({ issueCount: res.issues.length }); onSaved(); onClose(); }
  };
  return html`<${Modal} title=${isNew ? 'Add a key date' : 'Edit key date'} onClose=${onClose}
      footer=${html`${!isNew ? html`<button class="btn danger" disabled=${busy} onClick=${remove}>Delete</button>` : null}<span class="grow"></span>
        <button class="btn" onClick=${onClose}>Cancel</button><button class="btn primary" disabled=${busy || !form.title.trim() || !form.date} onClick=${save}>${isNew ? 'Add' : 'Save'}</button>`}>
    ${ev.school ? html`<div class="hint">From the school calendar. Your changes are kept; deleting hides it only for you.</div>` : null}
    <${TopicLinks} ev=${ev} />
    <div class="row wrap">
      <div class="field grow"><label for="ev-kind">Type</label><select id="ev-kind" class="input" value=${form.kind} onChange=${setKind}>
        ${Object.entries(EVENT_KIND).map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select></div>
      <div class="field grow"><label for="ev-date">Date</label><input id="ev-date" class="input" type="date" value=${form.date} onInput=${set('date')} /></div>
    </div>
    <div class="field"><label for="ev-title">What is it?</label><input id="ev-title" class="input" maxlength="160" placeholder=${form.kind === 'test' ? 'e.g. Units A and B' : form.kind === 'deadline' ? 'e.g. IA final draft' : form.kind === 'exam' ? 'e.g. Paper 1' : 'e.g. School trip'} value=${form.title} onInput=${set('title')} /></div>
    <div class="field"><label for="ev-sub">Subject</label><select id="ev-sub" class="input" value=${form.subject} onChange=${set('subject')}>
      <option value="">Core or general (TOK, EE, CAS…)</option>${me.subjects.map((s) => html`<option value=${s.subject}>${s.name}</option>`)}</select></div>
    <div class="field"><label for="ev-prep">Study time to plan before it (minutes)</label>
      <input id="ev-prep" class="input" type="number" min="0" max="1200" step="15" value=${form.prep} onInput=${set('prep')} />
      <div class="hint">${PREP_HINT[form.kind]}</div></div>
    <div class="field"><label for="ev-note">Note (optional)</label><input id="ev-note" class="input" maxlength="300" placeholder="e.g. chapters 8 to 10, afternoon session" value=${form.note} onInput=${set('note')} /></div>
  <//>`;
}

export function KeyDates({ query }) {
  const { data, error, reload } = useLoad(() => api('/api/events'), []);
  const [modal, setModal] = useState(null);
  const [showPast, setShowPast] = useState(false);
  const [filter, setFilter] = useState('all');
  const restore = async () => {
    if (!confirm('Bring back the school dates you deleted? Dates you changed stay as you set them.')) return;
    const res = await attempt(() => api('/api/events/restore-school', { method: 'POST' }));
    if (res) { store.set({ issueCount: res.issues.length }); toast('School dates restored.'); reload(); }
  };
  if (error) return html`<div class="page"><${ErrorBox} error=${error} retry=${reload} /></div>`;
  if (!data) return html`<div class="page"><${Spinner} label="Loading key dates" /></div>`;
  const today = data.today;
  const all = data.events.filter((e) => filter === 'all' || e.kind === filter);
  const past = all.filter((e) => e.date < today);
  const shown = showPast ? all : all.filter((e) => e.date >= today);
  const months = [];
  for (const e of shown) {
    const m = e.date.slice(0, 7);
    if (!months.length || months[months.length - 1].m !== m) months.push({ m, items: [] });
    months[months.length - 1].items.push(e);
  }
  const focus = Number(query.focus) || null;
  const monthName = (m) => new Date(Number(m.slice(0, 4)), Number(m.slice(5)) - 1, 1).toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
  return html`<div class="page">
    <div class="page-head">
      <div class="grow"><h1>Key dates</h1><div class="sub">Tests, coursework deadlines and exam papers. Tests and deadlines get study time in your plan before them; exam papers decide when each subject's revision ends.</div></div>
      <button class="btn primary" onClick=${() => setModal({})}><${Icon} name="plus" size=${17} /> Add date</button>
    </div>
    <div class="row wrap">
      <div class="seg" role="group" aria-label="Show">${[['all', 'All'], ['test', 'Tests'], ['deadline', 'Deadlines'], ['exam', 'Exams'], ['event', 'Other']].map(([k, v]) =>
        html`<button class=${filter === k ? 'on' : ''} aria-pressed=${filter === k} onClick=${() => setFilter(k)}>${v}</button>`)}</div>
      <span class="grow"></span>
      ${past.length ? html`<button class="btn sm ghost" onClick=${() => setShowPast(!showPast)}>${showPast ? 'Hide' : 'Show'} ${plural(past.length, 'past date')}</button>` : null}
    </div>
    ${!shown.length ? html`<div class="card"><div class="empty"><h3>No dates yet</h3><div>Add your school tests, IA and EE deadlines and your exam papers. The plan then makes room for them.</div>
      <button class="btn sm primary" style=${{ marginTop: '10px' }} onClick=${() => setModal({})}>Add the first date</button></div></div>` : null}
    ${months.map(({ m, items }) => html`<div class="card" key=${m}>
      <div class="card-title"><h2 class="grow">${monthName(m)}</h2><span class="muted small">${plural(items.length, 'date')}</span></div>
      <div class="stack tight">${items.map((e) => {
        const left = daysBetween(today, e.date);
        return html`<div role="button" tabindex="0" class=${'event-row' + (e.date < today ? ' past' : '') + (focus === e.id ? ' focus' : '')} key=${e.id} onClick=${() => setModal(e)}
            onKeyDown=${(k) => { if (k.target === k.currentTarget && (k.key === 'Enter' || k.key === ' ')) { k.preventDefault(); setModal(e); } }}>
          <span class="event-date"><b>${fmtDate(e.date)}</b><span class="muted small">${left === 0 ? 'today' : left > 0 ? `in ${plural(left, 'day')}` : `${plural(-left, 'day')} ago`}</span></span>
          <span class="grow"><span class=${'chip ' + (e.kind === 'exam' ? 'danger' : e.kind === 'event' ? '' : 'warn')}>${EVENT_KIND[e.kind]}</span>
            <strong> ${e.subject_name ? e.subject_name + ': ' : ''}${e.title}</strong>${e.school ? html` <span class="muted small">School</span>` : null}
            ${e.note ? html`<div class="muted small">${e.note}</div>` : null}<${TopicLinks} ev=${e} /></span>
          <span class="muted small nowrap">${e.prep_minutes ? fmtMin(e.prep_minutes) + ' prep' : ''}</span>
        </div>`;
      })}</div>
    </div>`)}
    <div><button class="btn sm ghost" onClick=${restore}>Restore school dates</button></div>
    <div class="hint">After adding or changing dates, press Re-plan on the Plan page so your schedule makes room for them. Exam papers on the same subject: add each one; revision for that subject ends the day before its first paper.</div>
    ${modal ? html`<${EventEditor} ev=${modal} onClose=${() => setModal(null)} onSaved=${reload} />` : null}
  </div>`;
}
