// Admin: students. Subjects and levels, hand-made plan files, re-planning and deleting an account. Counts only: no private text.
import { html, useState, useEffect, api, toast, attempt, useLoad, Icon, Modal, Spinner, ErrorBox, fmtDate, fmtHours, plural } from './core.js';

const GRADES = [1, 2, 3, 4, 5, 6, 7];
const seen = (s) => (s ? fmtDate(s.slice(0, 10), { year: true }) : 'never');

function SubjectRow({ username, s, busy, run }) {
  const [f, setF] = useState({ level: s.level, current_grade: s.current_grade, target_grade: s.target_grade });
  useEffect(() => setF({ level: s.level, current_grade: s.current_grade, target_grade: s.target_grade }), [s.level, s.current_grade, s.target_grade]);
  const dirty = f.level !== s.level || f.current_grade !== s.current_grade || f.target_grade !== s.target_grade;
  const key = encodeURIComponent(s.subject);
  const num = (k) => (e) => setF({ ...f, [k]: Number(e.target.value) });
  const save = () => run(() => api(`/api/admin/people/${username}/subjects/${key}`, { method: 'PATCH', body: f }), 'Saved.');
  const remove = () => confirm(`Remove ${s.name} from ${username}? Their unfinished sessions and topic progress for it are deleted; completed work is kept.`)
    && run(() => api(`/api/admin/people/${username}/subjects/${key}`, { method: 'DELETE' }), 'Subject removed.');
  return html`<tr>
    <td>${s.name}</td>
    <td><select class="input" aria-label=${s.name + ' level'} disabled=${s.levels.length < 2 || busy} value=${f.level} onChange=${(e) => setF({ ...f, level: e.target.value })}>${s.levels.map((l) => html`<option value=${l}>${l}</option>`)}</select></td>
    <td><select class="input" aria-label=${s.name + ' current grade'} disabled=${busy} value=${f.current_grade} onChange=${num('current_grade')}>${GRADES.map((g) => html`<option value=${g}>${g}</option>`)}</select></td>
    <td><select class="input" aria-label=${s.name + ' target grade'} disabled=${busy} value=${f.target_grade} onChange=${num('target_grade')}>${GRADES.map((g) => html`<option value=${g}>${g}</option>`)}</select></td>
    <td class="nowrap"><button class="btn sm primary" disabled=${busy || !dirty} onClick=${save}>Save</button> <button class="btn sm danger" disabled=${busy} onClick=${remove}>Remove</button></td></tr>`;
}

function AddSubject({ username, taken, busy, run }) {
  const { data } = useLoad(() => api('/api/catalog'), []);
  const [key, setKey] = useState('');
  const [level, setLevel] = useState('HL');
  const options = ((data && data.subjects) || []).filter((s) => !taken.includes(s.key));
  const chosen = options.find((s) => s.key === key);
  const add = () => run(() => api(`/api/admin/people/${username}/subjects`, { method: 'POST', body: { subject: key, level: chosen.levels.includes(level) ? level : chosen.levels[0] } }), 'Subject added (grades start at 4, target 6).').then((ok) => ok && setKey(''));
  return html`<div class="row wrap">
    <select class="input grow" aria-label="Subject to add" value=${key} onChange=${(e) => setKey(e.target.value)}><option value="">Add a subject…</option>${options.map((s) => html`<option value=${s.key}>${s.name}</option>`)}</select>
    <select class="input" aria-label="Level" value=${level} onChange=${(e) => setLevel(e.target.value)}><option>HL</option><option>SL</option></select>
    <button class="btn" disabled=${busy || !chosen} onClick=${add}><${Icon} name="plus" size=${16} /> Add</button></div>`;
}

function PlanTools({ p, busy, run, setBusy, setPerson }) {
  const [check, setCheck] = useState(null);
  const base = `/api/admin/people/${p.username}`;
  const pick = async (e) => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    let plan;
    try { plan = JSON.parse(await f.text()); } catch { toast('That file is not a plan file (not valid JSON).', { error: true }); return; }
    setBusy(true);
    const res = await attempt(() => api(`${base}/plan/load?dry_run=true`, { method: 'POST', body: plan }));
    setBusy(false);
    if (res) setCheck({ plan, name: f.name, ...res });
  };
  const load = async () => {
    setBusy(true);
    const res = await attempt(() => api(`${base}/plan/load`, { method: 'POST', body: check.plan }));
    setBusy(false);
    if (!res) return;
    setPerson(res.person);
    setCheck(null);
    toast(`Plan loaded for ${p.username}: ${res.summary.tasks} sessions from ${fmtDate(res.summary.first)} to ${fmtDate(res.summary.last, { year: true })}.`, { ms: 8000 });
  };
  const toAuto = () => confirm(`Switch ${p.username} to automatic planning? Their plan is rebuilt from today. Completed work and tasks they added themselves are kept; the rest of a hand-made plan is replaced.`)
    && run(() => api(`${base}/plan/reset`, { method: 'POST' }), 'Automatic planning is on.');
  const replan = () => run(() => api(`${base}/replan`, { method: 'POST' }), p.plan_mode === 'custom' ? 'Missed sessions moved forward.' : 'Plan rebuilt.');
  const s = check && check.summary;
  return html`<div class="stack">
    <div class="row wrap">
      <span class=${'chip ' + (p.plan_mode === 'custom' ? 'info' : '')}>${p.plan_mode === 'custom' ? 'Hand-made plan' : 'Automatic plan'}</span>
      ${p.plan && p.plan.generated_at ? html`<span class="muted small">${p.plan.title ? p.plan.title + ', ' : ''}${p.plan.tasks != null ? plural(p.plan.tasks, 'session') + ', ' : ''}built ${seen(p.plan.generated_at)}</span>` : null}</div>
    <div class="row wrap">
      <label class=${'btn' + (busy ? ' disabled' : '')}><${Icon} name="plus" size=${16} /> Load a plan file<input type="file" accept=".json,application/json" hidden disabled=${busy} onChange=${pick} /></label>
      ${p.plan_mode === 'custom' ? html`<button class="btn" disabled=${busy} onClick=${toAuto}>Switch to automatic plan</button>` : null}
      <button class="btn" disabled=${busy} onClick=${replan}>Re-plan</button></div>
    ${check ? html`<${Modal} title=${`Load ${check.name} for ${p.username}?`} onClose=${() => setCheck(null)} wide=${true} footer=${html`<button class="btn" onClick=${() => setCheck(null)}>Cancel</button>${check.ok ? html`<button class="btn primary" disabled=${busy} onClick=${load}>${busy ? html`<span class="spinner"></span> Loading…` : 'Load plan'}</button>` : null}`}>
      ${check.ok ? html`<p>${plural(s.tasks, 'session')} (${fmtHours(s.minutes)}) from ${fmtDate(s.first)} to ${fmtDate(s.last, { year: true })}, including ${plural(s.papers, 'past paper')}${s.days_changed ? html`, and new study time on ${plural(s.days_changed, 'day')}` : null}.</p>
        <p class="small muted">It replaces the ${plural(s.replaces, 'unfinished session')} in their plan now. Completed work and tasks they added themselves are kept. Re-plan then only catches up missed sessions.</p>`
      : html`<div class="banner danger"><${Icon} name="alert" /><div class="grow">This file cannot be loaded: ${plural(check.error_count, 'problem')}. Nothing was changed.</div></div>
        <ul class="small">${check.errors.map((e) => html`<li>${e}</li>`)}</ul>`}
      ${check.warnings.length ? html`<details><summary class="small">${plural(check.warning_count, 'warning')}</summary><ul class="small muted">${check.warnings.map((w) => html`<li>${w}</li>`)}</ul></details>` : null}
    <//>` : null}
  </div>`;
}

function Person({ username, onClose, onChanged }) {
  const { data, error, reload } = useLoad(() => api(`/api/admin/people/${username}`), [username]);
  const [fresh, setFresh] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirmText, setConfirmText] = useState('');
  const p = fresh || data;
  const setPerson = (x) => { setFresh(x); onChanged(); };
  const run = async (fn, msg) => {
    setBusy(true);
    const res = await attempt(fn);
    setBusy(false);
    if (!res) return false;
    if (res.person) setPerson(res.person);
    toast(msg + (res.replan_suggested ? ' Re-plan to fit the plan to it.' : ''));
    return true;
  };
  const del = async () => {
    setBusy(true);
    const res = await attempt(() => api(`/api/admin/people/${username}`, { method: 'DELETE', body: { confirm: confirmText } }));
    setBusy(false);
    if (res) { toast(`Deleted ${username}'s account.`); onChanged(); onClose(); }
  };
  return html`<${Modal} title=${p ? (p.display_name || p.username) + ' (' + p.username + ')' : username} wide=${true} onClose=${onClose} footer=${html`<button class="btn" onClick=${onClose}>Close</button>`}>
    ${error ? html`<${ErrorBox} error=${error} retry=${reload} />` : !p ? html`<${Spinner} />` : html`<div class="stack">
      <div class="muted small">${p.onboarded ? 'Set up' : 'Not set up yet'}. Last seen ${seen(p.last_seen)}. Joined ${seen(p.created_at)}. ${plural(p.counts.todo, 'open session')}, ${p.counts.done} done, ${plural(p.counts.key_dates, 'key date')}, ${plural(p.counts.works, 'work')} uploaded.
        ${p.settings.session_month ? ` Exams ${p.settings.session_month} ${p.settings.session_year}${p.settings.exam_start ? ', revision to ' + fmtDate(p.settings.exam_start, { year: true }) : ''}.` : ''}</div>
      <h3>Subjects</h3>
      ${p.subjects.length ? html`<div class="scroll-x"><table class="tbl"><thead><tr><th>Subject</th><th>Level</th><th>Grade now</th><th>Target</th><th></th></tr></thead><tbody>
        ${p.subjects.map((s) => html`<${SubjectRow} key=${s.subject} username=${p.username} s=${s} busy=${busy} run=${run} />`)}</tbody></table></div>` : html`<div class="muted small">No subjects.</div>`}
      <${AddSubject} username=${p.username} taken=${p.subjects.map((s) => s.subject)} busy=${busy} run=${run} />
      <h3>Plan</h3>
      <${PlanTools} p=${p} busy=${busy} run=${run} setBusy=${setBusy} setPerson=${setPerson} />
      <details><summary class="small">Next 14 days: ${plural(p.tasks.length, 'session')}</summary>
        ${p.tasks.length ? html`<div class="scroll-x"><table class="tbl"><tbody>${p.tasks.map((t) => html`<tr key=${t.id}><td class="nowrap">${fmtDate(t.date)}</td><td>${t.subject_name || ''}</td><td>${t.title}</td><td class="nowrap">${t.minutes} min</td><td>${t.status}</td></tr>`)}</tbody></table></div>` : html`<div class="muted small">Nothing planned.</div>`}</details>
      <details><summary class="small">Key dates: ${p.events.length} (${p.events.filter((e) => e.school).length} from the school, ${p.events.filter((e) => !e.school).length} their own)</summary>
        <div class="scroll-x"><table class="tbl"><tbody>${p.events.map((e) => html`<tr key=${e.id}><td class="nowrap">${fmtDate(e.date, { year: true })}</td><td>${e.kind}</td><td>${e.title}</td><td>${e.school ? (e.edited ? 'School, edited' : 'School') : 'Own'}</td></tr>`)}</tbody></table></div></details>
      <div class="banner danger stack"><div><b>Delete this account</b><div class="small">Removes their subjects, plan, key dates, progress, chats, uploaded works and grades for good. If they open IB God again they start from scratch. Type <code>${p.username}</code> to confirm.</div></div>
        <div class="row wrap"><input class="input grow" aria-label="Type the username to confirm" autocomplete="off" value=${confirmText} onInput=${(e) => setConfirmText(e.target.value)} />
          <button class="btn danger" disabled=${busy || confirmText !== p.username} onClick=${del}>Delete account</button></div></div>
    </div>`}
  <//>`;
}

export function AdminPeople() {
  const { data, error, reload } = useLoad(() => api('/api/admin/people'), []);
  const [open, setOpen] = useState(null);
  const [q, setQ] = useState('');
  if (error) return html`<${ErrorBox} error=${error} retry=${reload} />`;
  if (!data) return html`<${Spinner} label="Loading students" />`;
  const needle = q.trim().toLowerCase();
  const list = data.people.filter((u) => !needle || (u.username + ' ' + (u.display_name || '')).toLowerCase().includes(needle));
  return html`<div class="stack">
    <div class="card stack">
      <div class="card-title"><${Icon} name="user" /><h2 class="grow">Students</h2><span class="muted small">${plural(data.people.length, 'account')}</span><button class="btn sm" onClick=${reload}>Refresh</button></div>
      <input class="input" type="search" placeholder="Search by name or username" aria-label="Search students" value=${q} onInput=${(e) => setQ(e.target.value)} />
      <div class="scroll-x"><table class="tbl"><thead><tr><th>Student</th><th>Subjects</th><th>Last seen</th><th>Open sessions</th><th>Plan</th><th></th></tr></thead><tbody>
        ${list.map((u) => html`<tr key=${u.username}>
          <td><strong>${u.display_name || u.username}</strong><div class="muted small">${u.username}${u.onboarded ? '' : ', not set up'}</div></td>
          <td>${u.subjects.map((s) => html`<span class="chip" key=${s.subject} title=${`${s.name}: grade ${s.current_grade}, target ${s.target_grade}`}>${s.short} ${s.level}</span> `)}</td>
          <td class="nowrap">${seen(u.last_seen)}</td>
          <td>${u.todo}</td>
          <td><span class=${'chip ' + (u.plan_mode === 'custom' ? 'info' : '')}>${u.plan_mode === 'custom' ? 'Hand-made' : 'Auto'}</span></td>
          <td><button class="btn sm" onClick=${() => setOpen(u.username)}>Manage</button></td></tr>`)}</tbody></table></div>
      ${!list.length ? html`<div class="empty"><h3>No students match</h3></div>` : null}
    </div>
    ${open ? html`<${Person} username=${open} onClose=${() => setOpen(null)} onChanged=${reload} />` : null}
  </div>`;
}
