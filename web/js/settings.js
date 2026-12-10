// Settings: profile, exam session, weekly time, appearance, data controls and the admin panel.
import { html, useState, api, store, useStore, useLoad, attempt, toast, Icon, Spinner, Modal, fmtHours, fmtSize, fmtDate, plural, applyTheme, PALETTES, refreshMe } from './core.js';
import { WeekEditor } from './onboarding.js';
import { replanNow } from './today.js';

function Admin() {
  const { data, reload } = useLoad(() => api('/api/admin/status'), []);
  const rescan = async () => { const r = await attempt(() => api('/api/admin/rescan', { method: 'POST' })); if (r) { toast('Rescan started. New and changed files will appear as they are indexed.'); setTimeout(reload, 2500); } };
  if (!data) return html`<div class="card"><${Spinner} label="Loading server status" /></div>`;
  const ix = data.index;
  return html`<div class="card stack">
    <div class="card-title"><${Icon} name="settings" /><h2 class="grow">Server (admins only)</h2><a class="btn sm" href="#/admin">Admin tools</a><button class="btn sm" onClick=${reload}>Refresh</button><button class="btn sm primary" onClick=${rescan}>Rescan drive</button></div>
    <div class="row wrap small">
      <span class="chip ${ix.phase === 'idle' ? 'ok' : ix.phase === 'error' ? 'danger' : 'info'}">Indexer: ${ix.phase}</span>
      <span class="chip">${ix.text_done.toLocaleString()} / ${ix.text_total.toLocaleString()} files read</span>
      <span class="chip">Database ${fmtSize(data.db_bytes)}</span>
      <span class=${'chip ' + (data.access.error ? 'danger' : 'ok')} title=${data.access.error || ''}>FileBrowser access: ${data.access.error ? 'cannot read' : `${data.access.users} users, ${data.access.rules} rules`}</span>
      ${data.last_scan ? html`<span class="chip">Last scan ${new Date(data.last_scan.at * 1000).toLocaleString()}</span>` : null}
    </div>
    ${ix.error ? html`<div class="banner danger">${ix.error}</div>` : null}
    <div class="scroll-x"><table class="tbl"><thead><tr><th>Collection</th><th>Files</th><th>Text indexed</th><th>Pending</th><th>Unreadable</th></tr></thead>
      <tbody>${data.collections.map((c) => html`<tr key=${c.collection}><td>${c.collection}</td><td class="tnum">${c.files.toLocaleString()}</td><td class="tnum">${(c.indexed || 0).toLocaleString()}</td><td class="tnum">${c.pending || 0}</td><td class="tnum">${c.errors || 0}</td></tr>`)}</tbody></table></div>
    <div class="hint">Folders never indexed or served: ${data.excluded.join(', ') || 'none'}. "Unreadable" are mostly scanned PDFs without a text layer; they still appear in the library by name.</div>
    <div class="scroll-x"><table class="tbl"><thead><tr><th>User</th><th>Set up</th><th>Subjects</th><th>Last seen</th></tr></thead>
      <tbody>${data.users.map((u) => html`<tr key=${u.username}><td>${u.display_name || u.username} <span class="muted">(${u.username})</span></td><td>${u.onboarded ? 'yes' : 'no'}</td><td class="tnum">${u.subjects}</td><td>${u.last_seen ? u.last_seen.replace('T', ' ') : ''}</td></tr>`)}</tbody></table></div>
  </div>`;
}

const AI_PROMPT = `You are an expert IB Diploma study planner. Write my complete study plan as a plan file for the IB God app.

I have attached my planning brief (JSON). It contains:
- "today", and "days": the study minutes I have on each date. Never schedule more than that day's minutes, and nothing on days with 0.
- "settings": exam session, "exam_start" (first exam), and "content_deadline" (the date by which all new content must be learned).
- "subjects": level, current and target grade, paper components with their weights, "revision_ends", every syllabus topic with "coverage" (0 Not started, 1 Introduced, 2 Familiar, 3 Revised, 4 Secure) and "confidence" (1-5), and "papers": the past papers I can still use.
- "events": my key dates (tests, deadlines, exam papers), each with an "id".
- "plan_file": the exact format the app accepts.
I will also tell you more about myself below the line.

How to plan:
1. Learn every topic with coverage 0-2 before content_deadline. Start with the topics that are weakest, worth the most marks and needed for upcoming tests. HL-only topics count too if my level is HL.
2. Spaced repetition: after a topic is learned, schedule short reviews about 1, 3, 7, 14 and 30 days later. Interleave subjects; never put more than about 2 hours of one subject on one day.
3. Before each test (kind "test"), add 2-4 prep sessions ending the day before, with "event" set to that key date's id and "topic_code" set to the topic it covers. Before each deadline, spread the coursework over the preceding weeks, not the last day.
4. After content_deadline: only revision, mixed exam-style practice and timed past papers. Use papers from "papers" exactly as written there (component and sitting), oldest first, keep the newest for the last weeks, and add a "paper_review" (marking) session for every paper within 2 days.
5. From exam_start: exam by exam, with a final review of each subject the day before its papers.
6. Session length 30-120 minutes. Each task needs a short, specific "detail": what to do and how to check it (brain dump, exam questions, mark with the markscheme, error log).
7. Use "topic_code" from the brief for every learn, practice and review task, so the app can link notes, textbook pages and exam questions.

Output: one JSON plan file in the "ibgod-plan" format from plan_file, with every date between today and the last exam that has study time. Check before answering: dates are YYYY-MM-DD, subject keys and topic codes exist in the brief, each day's total is within its minutes, and every "event" id exists. If you can run code, build the file with a short program so the dates and totals are exact, and give it to me as a downloadable file called plan.json. If you cannot, put the whole JSON in one code block and nothing else.

---
About me (fill in):
- My goal:
- Days I am away or have off (and whether I can study then):
- My school timetable / when I can study on school days:
- What my next tests cover (if my teacher said):
- Coursework status (IA, EE, TOK drafts done or not):
- Subjects or topics I find hardest:
- How I like to study (session length, morning or evening, breaks):`;

function AiPrompt() {
  const copy = async () => {
    try { await navigator.clipboard.writeText(AI_PROMPT); toast('Prompt copied. Paste it into your AI chat and attach your planning brief.'); }
    catch { const t = document.getElementById('ai-plan-prompt'); t.select(); toast('Press Ctrl+C (or Cmd+C) to copy the selected prompt.'); }
  };
  return html`<details class="stack tight">
    <summary class="small"><b>Let an AI write your plan</b> (ChatGPT, Claude, Gemini…)</summary>
    <ol class="small">
      <li>Download your <b>Planning brief</b> above.</li>
      <li>Copy the prompt below into a new chat, fill in the "About me" lines at the end, and attach the brief.</li>
      <li>The more of these you add, the smarter the plan: your goal and deadlines, days away or off, your school timetable, what your next tests cover, where your coursework stands, what you find hardest, and how you like to study. Also attach the school's test and deadline lists if you have them. Before downloading the brief, update your subject checklists and add your key dates in IB God, because the AI plans from them.</li>
      <li>Save the AI's answer as <b>plan.json</b> and use <b>Load a plan file</b>. IB God checks it first and lists any problems; paste those back to the AI and ask it to fix them.</li>
    </ol>
    <div class="row"><span class="grow small muted">Prompt</span><button class="btn sm primary" onClick=${copy}><${Icon} name="file" size=${16} /> Copy prompt</button></div>
    <textarea id="ai-plan-prompt" class="input small" readonly rows="10" value=${AI_PROMPT} onFocus=${(e) => e.target.select()}></textarea>
  </details>`;
}

function PlanSource() {
  const { me } = useStore();
  const custom = me.settings.plan_mode === 'custom';
  const [check, setCheck] = useState(null);
  const [busy, setBusy] = useState(false);
  const pick = async (e) => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    let plan;
    try { plan = JSON.parse(await f.text()); } catch { toast('That file is not a plan file (not valid JSON).', { error: true }); return; }
    setBusy(true);
    const res = await attempt(() => api('/api/plan/import?dry_run=true', { method: 'POST', body: plan }));
    setBusy(false);
    if (res) setCheck({ plan, name: f.name, ...res });
  };
  const load = async () => {
    setBusy(true);
    const res = await attempt(() => api('/api/plan/import', { method: 'POST', body: check.plan }));
    setBusy(false);
    if (!res) return;
    store.set({ me: res.me, issueCount: res.issues.length });
    setCheck(null);
    toast(`Plan loaded: ${res.summary.tasks} sessions from ${fmtDate(res.summary.first)} to ${fmtDate(res.summary.last, { year: true })}.`, { ms: 8000 });
  };
  const toAuto = async () => {
    if (!confirm('Switch to automatic planning? IB God rebuilds your plan from today. Completed work and tasks you added yourself are kept; the rest of the hand-made plan is replaced.')) return;
    setBusy(true);
    const res = await attempt(() => api('/api/plan/mode', { method: 'POST', body: { mode: 'auto' } }));
    setBusy(false);
    if (res) { store.set({ me: res.me, issueCount: res.issues.length }); toast(`Automatic planning is on: ${res.summary.tasks} sessions scheduled.`); }
  };
  const s = check && check.summary;
  return html`<div class="card stack">
    <div class="card-title"><${Icon} name="calendar" /><h2 class="grow">Plan source</h2><span class=${'chip ' + (custom ? 'info' : '')}>${custom ? 'Hand-made plan' : 'Automatic'}</span></div>
    <p class="small">${custom
      ? 'Your plan was written by hand and loaded from a plan file. Re-plan only moves missed sessions forward; nothing else is rebuilt.'
      : 'IB God builds your plan from your checklist, grades, time and key dates, and rebuilds it when you re-plan.'}</p>
    <div class="row wrap">
      <a class="btn" href="/api/plan/brief" download><${Icon} name="file" size=${16} /> Planning brief</a>
      <a class="btn" href="/api/plan/export" download><${Icon} name="file" size=${16} /> Export plan</a>
      <label class=${'btn' + (busy ? ' disabled' : '')}><${Icon} name="plus" size=${16} /> Load a plan file<input type="file" accept=".json,application/json" hidden disabled=${busy} onChange=${pick} /></label>
      ${custom ? html`<button class="btn" disabled=${busy} onClick=${toAuto}>Switch to automatic</button>` : null}
    </div>
    <div class="hint">The planning brief has everything needed to write a plan by hand: your time per day, checklist, unused past papers and key dates. A plan file lists sessions by date; the brief describes the format. Export gives your current plan in the same format, so you can edit it and load it back.</div>
    <${AiPrompt} />
    ${check ? html`<${Modal} title=${'Load ' + check.name + '?'} onClose=${() => setCheck(null)} wide=${true} footer=${html`<button class="btn" onClick=${() => setCheck(null)}>Cancel</button>${check.ok ? html`<button class="btn primary" disabled=${busy} onClick=${load}>${busy ? html`<span class="spinner"></span> Loading…` : 'Load plan'}</button>` : null}`}>
      ${check.ok ? html`<p>${plural(s.tasks, 'session')} (${fmtHours(s.minutes)}) from ${fmtDate(s.first)} to ${fmtDate(s.last, { year: true })}, including ${plural(s.papers, 'past paper')}${s.days_changed ? html`, and new study time on ${plural(s.days_changed, 'day')}` : null}.</p>
        <p class="small muted">It replaces the ${plural(s.replaces, 'unfinished session')} in your plan now. Completed work and tasks you added yourself are kept. Re-plan then only catches up missed sessions.</p>`
      : html`<div class="banner danger"><${Icon} name="alert" /><div class="grow">This file cannot be loaded: ${plural(check.error_count, 'problem')}. Nothing was changed.</div></div>
        <ul class="small">${check.errors.map((e) => html`<li>${e}</li>`)}</ul>`}
      ${check.warnings.length ? html`<details><summary class="small">${plural(check.warning_count, 'warning')}</summary><ul class="small muted">${check.warnings.map((w) => html`<li>${w}</li>`)}</ul></details>` : null}
    <//>` : null}
  </div>`;
}

export function Settings() {
  const { me } = useStore();
  const [name, setName] = useState(me.display_name || '');
  const [month, setMonth] = useState(me.settings.session_month || 'May');
  const [year, setYear] = useState(me.settings.session_year || new Date().getFullYear() + 1);
  const [examStart, setExamStart] = useState(me.settings.exam_start || '');
  const [contentBy, setContentBy] = useState(me.settings.content_deadline || '');
  const [week, setWeek] = useState(me.settings.weekly_minutes || [90, 90, 90, 90, 0, 180, 180]);
  const [confirmText, setConfirmText] = useState('');
  const [busy, setBusy] = useState(false);
  const years = [];
  for (let y = new Date(me.today).getFullYear(); y <= new Date(me.today).getFullYear() + 3; y++) years.push(y);
  if (!years.includes(Number(year))) years.unshift(Number(year));

  const save = async (body, msg) => {
    setBusy(true);
    const res = await attempt(() => api('/api/settings', { method: 'PUT', body }));
    setBusy(false);
    if (!res) return;
    store.set({ me: res.me, issueCount: res.issues.issues.length });
    if (res.replan_suggested) toast((msg || 'Saved.') + ' Re-plan so your schedule uses the new settings.', { ms: 9000, action: { label: 'Re-plan now', run: () => replanNow(true) } });
    else toast(msg || 'Saved.');
  };
  const theme = me.settings.theme || 'auto';
  const palette = me.settings.palette || 'ink';
  const setTheme = (t) => { applyTheme(t, palette); save({ theme: t }, 'Appearance saved.'); };
  const setPalette = (p) => { applyTheme(theme, p); save({ palette: p }, 'Colours saved.'); };
  const removeSubject = async (s) => {
    if (!confirm(`Remove ${s.name}? Its unfinished sessions are deleted; completed work is kept.`)) return;
    const res = await attempt(() => api(`/api/subjects/${encodeURIComponent(s.subject)}`, { method: 'DELETE' }));
    if (res) { store.set({ me: res.me }); toast('Subject removed.', { ms: 9000, action: { label: 'Re-plan now', run: () => replanNow(true) } }); }
  };
  const wipe = async () => {
    const res = await attempt(() => api('/api/account/delete', { method: 'POST', body: { confirm: 'DELETE' } }));
    if (res) { toast('Your IB God data was deleted.'); await attempt(refreshMe); location.hash = '#/today'; }
  };

  return html`<div class="page">
    <div class="page-head"><div class="grow"><h1>Settings</h1><div class="sub">Signed in as ${me.display_name} (${me.username}) through the school login.</div></div>
      <a class="btn" href=${me.links.logout}><${Icon} name="logout" size=${16} /> Sign out</a></div>

    <div class="grid two">
      <div class="card stack">
        <div class="card-title"><${Icon} name="user" /><h2>Profile and exams</h2></div>
        <div class="field"><label for="st-name">Name</label><input id="st-name" class="input" maxlength="80" value=${name} onInput=${(e) => setName(e.target.value)} /></div>
        <div class="field"><label>Exam session</label><div class="row wrap">
          <div class="seg">${['May', 'November'].map((m) => html`<button class=${month === m ? 'on' : ''} onClick=${() => setMonth(m)}>${m}</button>`)}</div>
          <div class="seg">${years.map((y) => html`<button class=${Number(year) === y ? 'on' : ''} onClick=${() => setYear(y)}>${y}</button>`)}</div></div></div>
        <div class="field"><label for="st-exam">First exam date (optional)</label><input id="st-exam" class="input" type="date" value=${examStart} onInput=${(e) => setExamStart(e.target.value)} />
          <div class="hint">By default the plan runs to the usual start of the session (27 April or 27 October). Enter your school's first exam date for accuracy. Your exam papers in <a href="#/dates">Key dates</a> set each subject's end.</div></div>
        <div class="field"><label for="st-content">Finish new content by (optional)</label><input id="st-content" class="input" type="date" value=${contentBy} onInput=${(e) => setContentBy(e.target.value)} />
          <div class="hint">Every topic you have not yet revised is learned and practised before this date. After it, your plan has only revision and past papers (plus test prep and coursework). Leave empty to spread new content up to the exams.</div></div>
        <button class="btn primary" disabled=${busy} onClick=${() => save({ display_name: name.trim() || null, session_month: month, session_year: Number(year), ...(examStart ? { exam_start: examStart } : { clear_exam_start: true }), ...(contentBy ? { content_deadline: contentBy } : { clear_content_deadline: true }) }, 'Profile saved.')}>Save</button>
      </div>

      <div class="card stack">
        <div class="card-title"><${Icon} name="clock" /><h2 class="grow">Weekly study time</h2><span class="chip">${fmtHours(week.reduce((a, b) => a + b, 0))}/week</span></div>
        <${WeekEditor} value=${week} onChange=${setWeek} />
        <button class="btn primary" disabled=${busy} onClick=${() => save({ weekly_minutes: week }, 'Study time saved.')}>Save study time</button>
        <div class="hint">For one-off changes (a trip, a free day), tap that day's header in the Plan instead.</div>
      </div>
    </div>

    <${PlanSource} />

    <div class="card stack">
      <div class="card-title"><${Icon} name="target" /><h2 class="grow">Subjects</h2><a class="btn sm" href="#/setup"><${Icon} name="pen" size=${14} /> Edit subjects, levels and textbooks</a></div>
      ${me.subjects.map((s) => html`<div class="row" key=${s.subject}><a class="grow" href=${'#/subjects/' + encodeURIComponent(s.subject)}>${s.name}</a><span class="chip">${s.level}</span><span class="tnum small">${s.current_grade} → ${s.target_grade}</span>
        <button class="btn ghost icon" aria-label=${'Remove ' + s.name} onClick=${() => removeSubject(s)}><${Icon} name="trash" size=${16} /></button></div>`)}
    </div>

    <div class="grid two">
      <div class="card stack">
        <div class="card-title"><${Icon} name="moon" /><h2>Appearance</h2></div>
        <div class="seg" role="group" aria-label="Light or dark">${[['auto', 'Match device'], ['light', 'Light'], ['dark', 'Dark']].map(([k, n]) => html`<button class=${theme === k ? 'on' : ''} aria-pressed=${theme === k} onClick=${() => setTheme(k)}>${n}</button>`)}</div>
        <div class="field"><span class="label" id="st-pal">Colours</span>
          <div class="palette-pick" role="group" aria-labelledby="st-pal">${PALETTES.map(([k, n, d]) => html`<button key=${k} class=${palette === k ? 'on' : ''} aria-pressed=${palette === k} title=${d} onClick=${() => setPalette(k)}>
            <span class="pp-sample" data-palette=${k} aria-hidden="true"><i></i><i></i></span><span>${n}</span></button>`)}</div></div>
        <div class="hint">On a phone, use your browser's "Add to Home Screen" to install IB God like an app.</div>
      </div>
      <div class="card stack">
        <div class="card-title"><${Icon} name="file" /><h2>Your data</h2></div>
        <div class="row wrap"><a class="btn" href="/api/export" download>Download everything (JSON)</a></div>
        <div class="hint">Your plan, grades, chats and submitted drafts are stored only on this server and are visible only to you. Server admins can see that you have an account and when you last used it.</div>
        <hr class="divider" />
        <div class="field"><label for="st-del">Delete all my IB God data</label>
          <div class="row wrap"><input id="st-del" class="input grow" placeholder="Type DELETE to confirm" value=${confirmText} onInput=${(e) => setConfirmText(e.target.value)} />
            <button class="btn danger" disabled=${confirmText !== 'DELETE'} onClick=${wipe}>Delete</button></div>
          <div class="hint">Removes your plan, grades, checklist, progress and uploaded works permanently. Your school login is not affected.</div></div>
      </div>
    </div>

    ${me.is_admin ? html`<${Admin} />` : null}
  </div>`;
}
