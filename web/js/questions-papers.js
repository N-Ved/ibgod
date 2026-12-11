// Questions: made-up exam papers. Build one from the bank, print it (or its markscheme), or sit it here against the clock, then mark it.
import { html, useState, useEffect, useRef, useLoad, attempt, toast, go, Icon, Spinner, ErrorBox, subjectClass, plural, fmtMin } from './core.js';
import { qb, csv, apiQuery, loadSubjects, subjName, QContent, ScorePick, TimerView, makeTimer, isDojo, levelLabel, fmtWhen, marksLabel } from './questions-common.js';
import { TopicPicker } from './questions-browse.js';

// ───────── the list, and the form that makes a paper ─────────
function Maker({ query }) {
  const subs = useLoad(() => loadSubjects(), []);
  const [f, setF] = useState({ subject: query.subject || '', level: query.level === 'any' ? '' : query.level || '', paper: query.paper || '', topic: csv(query.topic), practice: false, fresh: true, marks: '' });
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  const subjects = subs.data ? subs.data.subjects : [];
  const set = (patch) => setF((cur) => ({ ...cur, ...patch }));
  useEffect(() => {
    if (!subs.data) return;
    setF((cur) => {
      let n = cur;
      if (!n.subject) { const first = subjects.find((s) => s.mine) || subjects[0]; if (!first) return cur; n = { ...n, subject: first.key }; }
      const s = subjects.find((x) => x.key === n.subject);
      if (s && !n.level) n = { ...n, level: (s.mine && s.level) || 'HL' };
      if (s && !n.paper && s.papers && s.papers.length) n = { ...n, paper: s.papers[0].paper };
      return n;
    });
  }, [subs.data]);
  const subj = subjects.find((s) => s.key === f.subject);
  const paper = ((subj && subj.papers) || []).find((p) => p.paper === f.paper);
  const topics = useLoad(() => (f.subject ? qb(`/subjects/${encodeURIComponent(f.subject)}/topics?` + apiQuery({ level: f.level })) : Promise.resolve(null)), [f.subject, f.level]);
  const make = async () => {
    setBusy(true);
    const body = { subject: f.subject, level: f.level, paper: f.paper, include_practice: f.practice, avoid_done: f.fresh };
    if (f.topic.length) body.topics = f.topic;
    if (f.marks) body.total_marks = Number(f.marks);
    const res = await attempt(() => qb('/papers', { method: 'POST', body }));
    setBusy(false);
    if (res) go('#/questions/papers/' + res.id);
  };
  if (subs.error) return html`<${ErrorBox} error=${subs.error} retry=${subs.reload} />`;
  if (!subs.data) return html`<${Spinner} />`;
  return html`<div class="card stack" style=${{ maxWidth: '720px' }}>
    <div class="card-title"><${Icon} name="plus" /><h2>Make a paper</h2></div>
    <div class="field"><label for="pp-subject">Subject</label><select id="pp-subject" class="input" value=${f.subject} onChange=${(e) => { const s = subjects.find((x) => x.key === e.target.value); set({ subject: e.target.value, topic: [], level: (s && s.mine && s.level) || 'HL', paper: s && s.papers && s.papers[0] ? s.papers[0].paper : '' }); }}>
      ${subjects.map((s) => html`<option value=${s.key}>${s.name}${s.mine ? '' : ' (not yours)'}</option>`)}</select></div>
    <div class="row wrap">
      <div class="field"><span class="label" id="pp-level">Level</span><div class="seg" role="group" aria-labelledby="pp-level">${['SL', 'HL'].map((k) => html`<button key=${k} class=${f.level === k ? 'on' : ''} onClick=${() => set({ level: k })}>${k}</button>`)}</div></div>
      <div class="field grow"><label for="pp-paper">Paper</label><select id="pp-paper" class="input" value=${f.paper} onChange=${(e) => set({ paper: e.target.value })}>
        ${((subj && subj.papers) || []).map((p) => html`<option value=${p.paper}>${p.label || 'Paper ' + p.paper}</option>`)}</select></div>
    </div>
    ${paper ? html`<div class="hint">${paper.label || 'Paper ' + paper.paper}: ${paper.minutes ? fmtMin(paper.minutes) : 'time varies'}${paper.typical_marks ? `, ${paper.typical_marks} marks` : ''}${paper.mcq ? ', multiple choice' : ''}${paper.calculator === true ? ', calculator allowed' : paper.calculator === false ? ', no calculator' : ''}.</div>` : null}
    <div class="field"><span class="label">Topics</span><div class="row wrap">
      <div class="seg" role="group" aria-label="Topics"><button class=${f.topic.length ? '' : 'on'} onClick=${() => set({ topic: [] })}>Whole syllabus</button><button class=${f.topic.length ? 'on' : ''} disabled=${!topics.data} onClick=${() => setPicking(true)}>${f.topic.length ? plural(f.topic.length, 'topic') : 'Pick topics'}</button></div></div></div>
    <div class="field" style=${{ maxWidth: '240px' }}><label for="pp-marks">Total marks (optional)</label><input id="pp-marks" class="input" type="number" inputmode="numeric" min="1" placeholder=${paper && paper.typical_marks ? 'Full paper: ' + paper.typical_marks : 'Full paper'} value=${f.marks} onInput=${(e) => set({ marks: e.target.value.replace(/\D/g, '') })} />
      <div class="hint">Smaller than the full paper gives a shorter paper, with the time shortened to match.</div></div>
    <label class="switch"><input type="checkbox" checked=${f.fresh} onChange=${(e) => set({ fresh: e.target.checked })} /> Leave out questions I have done</label>
    <label class="switch"><input type="checkbox" checked=${f.practice} onChange=${(e) => set({ practice: e.target.checked })} /> Add RevisionDojo practice questions</label>
    <div><button class="btn primary" disabled=${busy || !f.subject || !f.paper} onClick=${make}>${busy ? 'Building the paper…' : 'Make the paper'}</button></div>
    ${picking && topics.data ? html`<${TopicPicker} units=${topics.data.units} untagged=${0} selected=${f.topic} onChange=${(t) => set({ topic: t })} onClose=${() => setPicking(false)} />` : null}
  </div>`;
}

export function Papers({ query }) {
  const { data, error, reload, setData } = useLoad(() => qb('/papers'), []);
  const remove = async (p, e) => {
    e.preventDefault(); e.stopPropagation();
    if (!confirm(`Delete "${p.title}"? Your marks for it are deleted too.`)) return;
    const res = await attempt(() => qb('/papers/' + p.id, { method: 'DELETE' }));
    if (res !== undefined) setData((d) => ({ ...d, papers: d.papers.filter((x) => x.id !== p.id) }));
  };
  return html`<div class="page">
    <div class="page-head"><div class="grow"><a class="small" href="#/questions"><${Icon} name="left" size=${14} /> Questions</a><h1>Papers</h1>
      <div class="sub">Exam-style papers made from the bank. Print one, or sit it here against the clock.</div></div></div>
    <${Maker} query=${query} />
    <div class="card stack"><div class="card-title"><${Icon} name="file" /><h2>Your papers</h2></div>
      ${error ? html`<${ErrorBox} error=${error} retry=${reload} />` : !data ? html`<${Spinner} />`
        : !data.papers.length ? html`<div class="hint">No papers yet. Make your first one above.</div>`
        : html`<div class="res-list">${data.papers.map((p) => html`<a class=${'res ' + subjectClass(p.subject)} key=${p.id} href=${'#/questions/papers/' + p.id}>
          <span class="res-ico"><${Icon} name="file" size=${16} /></span>
          <span class="grow"><div class="res-t">${p.title}</div><div class="res-s">${levelLabel(p.level)} · ${p.total_marks} marks · ${fmtMin(p.minutes)} · ${fmtWhen(p.created)}</div></span>
          ${p.status === 'done' ? html`<span class=${'chip ' + (p.score / p.total_marks >= 0.7 ? 'ok' : p.score / p.total_marks >= 0.5 ? 'warn' : 'danger')}>${p.score}/${p.total_marks}</span>` : html`<span class="chip">not marked</span>`}
          <button class="btn ghost icon" aria-label=${'Delete ' + p.title} onClick=${(e) => remove(p, e)}><${Icon} name="trash" size=${16} /></button></a>`)}</div>`}
    </div>
  </div>`;
}

// ───────── one paper ─────────
async function waitMath(root, ms = 12000) {
  const t0 = Date.now();
  while (root && root.querySelector('.qb-tex-wait') && Date.now() - t0 < ms) await new Promise((r) => setTimeout(r, 100));
  await new Promise((r) => setTimeout(r, 150));
}

function Marking({ paper, timer, onSaved }) {
  const dojo = (q) => isDojo(q) || /dojo|village/i.test(q.uid || '');
  const qs = paper.sections.flatMap((s) => s.questions);
  const [scores, setScores] = useState(() => (paper.result && paper.result.scores) || {});
  const [open, setOpen] = useState({});
  const [busy, setBusy] = useState(false);
  const got = Object.values(scores).reduce((a, n) => a + n, 0);
  const marked = qs.filter((q) => scores[q.uid] !== undefined);
  const save = async () => {
    setBusy(true);
    const seconds = timer ? Math.round(timer.ms() / 1000) : (paper.result && paper.result.seconds) || 0;
    // Each answer also counts in the question's own history, so wrong ones come back in Review.
    await Promise.all(marked.map((q) => qb('/attempts', { method: 'POST', body: { uid: q.uid, score: scores[q.uid], max: q.marks, mode: 'paper', paper_id: paper.id} }).catch(() => null)));
    const res = await attempt(() => qb(`/papers/${paper.id}/result`, { method: 'POST', body: { scores, seconds } }));
    setBusy(false);
    if (res) { toast(`Saved: ${got} of ${paper.total_marks}.`); onSaved({ scores, seconds, at: new Date().toISOString() }); }
  };
  return html`<div class="card stack qb-noprint" id="qb-marking">
    <div class="card-title"><${Icon} name="target" /><h2 class="grow">Mark your paper</h2><span class="tnum"><b>${got}</b> / ${paper.total_marks}</span></div>
    <div class="hint">Check each answer against the markscheme and give yourself the marks. Be strict.</div>
    <div class="stack">${qs.map((q) => html`<div class="qb-markrow" key=${q.uid}>
      <div class="row wrap"><b class="grow">Question ${q.number} <span class="muted small">${q.ref} · ${marksLabel(q.marks)}</span></b>
        <button class="btn sm" aria-expanded=${!!open[q.uid]} onClick=${() => setOpen({ ...open, [q.uid]: !open[q.uid] })}>${open[q.uid] ? 'Hide markscheme' : 'Markscheme'}</button></div>
      ${open[q.uid] ? html`<div class="qb-ms-card card"><${QContent} html=${q.ms_html} dojo=${dojo(q)} className="qb-ms" /></div>` : null}
      <${ScorePick} max=${q.marks} mcq=${paper.mcq} value=${scores[q.uid] === undefined ? null : scores[q.uid]} onPick=${(n) => setScores({ ...scores, [q.uid]: n })} />
    </div>`)}</div>
    <div class="row wrap"><button class="btn primary" disabled=${busy || !marked.length} onClick=${save}>${busy ? 'Saving…' : paper.result ? 'Save changes' : 'Save my result'}</button>
      <span class="hint">${marked.length} of ${qs.length} marked${paper.result ? '. Saved before: ' + fmtWhen(paper.result.at) : ''}</span></div>
  </div>`;
}

export function PaperView({ id }) {
  const { data: paper, error, reload, setData } = useLoad(() => qb('/papers/' + encodeURIComponent(id)), [id]);
  const [timer, setTimer] = useState(null);
  const [phase, setPhase] = useState('idle'); // idle | running | marking
  const [printMs, setPrintMs] = useState(false);
  const paperRef = useRef(null);
  if (error) return html`<div class="page"><${ErrorBox} error=${error} retry=${reload} /></div>`;
  if (!paper) return html`<div class="page"><${Spinner} label="Loading the paper" /></div>`;

  const dojo = (q) => isDojo(q) || /dojo|village/i.test(q.uid || '');
  const print = async (kind) => {
    if (kind === 'ms') { setPrintMs(true); await new Promise((r) => setTimeout(r, 60)); await waitMath(document.querySelector('.qb-msdoc')); } else await waitMath(paperRef.current);
    const root = document.documentElement;
    const clear = () => { delete root.dataset.print; window.removeEventListener('afterprint', clear); setPrintMs(false); };
    root.dataset.print = kind;
    window.addEventListener('afterprint', clear);
    window.print();
  };
  const finish = () => { if (timer) timer.pause(); setPhase('marking'); setTimeout(() => { const el = document.getElementById('qb-marking'); if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' }); }, 50); };
  const remove = async () => {
    if (!confirm('Delete this paper and your marks for it?')) return;
    const res = await attempt(() => qb('/papers/' + paper.id, { method: 'DELETE' }));
    if (res !== undefined) go('#/questions/papers');
  };
  const running = phase === 'running';
  const showMarking = phase === 'marking' || !!paper.result;
  return html`<div class=${'page qb-papage ' + subjectClass(paper.subject)}>
    <div class="page-head qb-noprint"><div class="grow"><a class="small" href="#/questions/papers"><${Icon} name="left" size=${14} /> Papers</a><h1>${paper.title}</h1>
      <div class="sub">${subjName(paper)} · ${levelLabel(paper.level)} · ${paper.paper_label} · ${paper.total_marks} marks · ${fmtMin(paper.minutes)}${paper.result ? ` · you scored ${Object.values(paper.result.scores).reduce((a, n) => a + n, 0)} / ${paper.total_marks}` : ''}</div></div>
      <div class="row wrap">
        ${running ? null : html`<button class="btn primary" onClick=${() => { setTimer(makeTimer(true)); setPhase('running'); window.scrollTo(0, 0); }}><${Icon} name="clock" size=${16} /> Start timed attempt</button>`}
        <button class="btn" onClick=${() => print('paper')}><${Icon} name="file" size=${16} /> Print paper</button>
        <button class="btn" onClick=${() => print('ms')}><${Icon} name="check" size=${16} /> Print markscheme</button>
        <button class="btn ghost icon" aria-label="Delete this paper" onClick=${remove}><${Icon} name="trash" size=${16} /></button>
      </div></div>
    ${running ? html`<div class="card row wrap qb-sticky qb-noprint"><${TimerView} timer=${timer} limitMs=${paper.minutes * 60000} label="Time left" /><span class="grow"></span>
      <button class="btn primary" onClick=${finish}>Finish and mark</button></div>` : null}

    <article class="card qb-paper" data-print-area="paper" ref=${paperRef}>
      <header class="qb-cover">
        <div class="qb-cover-sub">${subjName(paper)}</div>
        <h2 class="qb-cover-title">${paper.paper_label}</h2>
        <div class="qb-cover-sub">${levelLabel(paper.level)}</div>
        <dl class="qb-cover-facts"><div><dt>Time allowed</dt><dd>${fmtMin(paper.minutes)}</dd></div><div><dt>Maximum marks</dt><dd>${paper.total_marks}</dd></div>
          ${paper.calculator === true ? html`<div><dt>Calculator</dt><dd>Allowed</dd></div>` : paper.calculator === false ? html`<div><dt>Calculator</dt><dd>Not allowed</dd></div>` : null}</dl>
        <div class="qb-candidate">Candidate name: <span class="qb-line"></span></div>
        ${paper.instructions && paper.instructions.length ? html`<div class="qb-instr"><b>Instructions to candidates</b><ul>${paper.instructions.map((t, i) => html`<li key=${i}>${t}</li>`)}</ul></div>` : null}
      </header>
      ${paper.sections.map((s, si) => html`<section class="qb-section" key=${si}>
        ${s.name ? html`<h3 class="qb-section-name">${s.name}</h3>` : null}
        ${s.questions.map((q) => html`<div class=${'qb-q' + (q.marks >= 12 ? ' qb-big' : '')} key=${q.uid}>
          <div class="qb-qhead"><b>${q.number}.</b><span class="qb-qmarks">[${q.marks}]</span></div>
          <${QContent} html=${q.q_html} dojo=${dojo(q)} eager=${true} />
        </div>`)}
      </section>`)}
      <div class="center muted small qb-end">End of the paper</div>
    </article>

    ${showMarking ? html`<${Marking} paper=${paper} timer=${timer} onSaved=${(result) => setData((p) => ({ ...p, result }))} />`
      : html`<div class="row qb-noprint"><button class="btn" onClick=${() => setPhase('marking')}>I have finished: mark my answers</button></div>`}

    ${printMs ? html`<section class="qb-msdoc" data-print-area="ms">
      <h2>${paper.title}: markscheme</h2>
      ${paper.sections.flatMap((s) => s.questions).map((q) => html`<div class="qb-q" key=${q.uid}><div class="qb-qhead"><b>${q.number}.</b><span class="qb-qmarks">[${q.marks}]</span></div>
        <${QContent} html=${q.ms_html} dojo=${dojo(q)} eager=${true} className="qb-ms" /></div>`)}
    </section>` : null}
  </div>`;
}
