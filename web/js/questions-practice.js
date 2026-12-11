// Questions: practice. Set up a run of questions, answer them one at a time (against the clock if you like), mark yourself, see how it went.
import { html, useState, useEffect, api, useLoad, attempt, Icon, Bar, Spinner, ErrorBox, subjectClass, plural, pct, fmtMin } from './core.js';
import { qb, qhash, csv, apiQuery, loadSubjects, setListCtx, SOURCES, levelLabel, useTimer, TimerView, fmtClock } from './questions-common.js';
import { QuestionView, useQuestion } from './questions-view.js';
import { TopicPicker } from './questions-browse.js';

const COUNTS = [5, 10, 15, 20, 30, 40];
const STATUS = [['', 'Any'], ['new', 'New ones'], ['wrong', 'Ones I got wrong'], ['flagged', 'Flagged']];

function Setup({ query, onStart }) {
  const subs = useLoad(() => loadSubjects(), []);
  const [f, setF] = useState({ subject: query.subject || '', level: query.level === 'any' ? '' : query.level || '', paper: query.paper || '', topic: csv(query.topic), count: 10, scope: 'syllabus', source: [], status: '', timed: false });
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [avail, setAvail] = useState(null);
  const subjects = subs.data ? subs.data.subjects : [];
  const subj = subjects.find((s) => s.key === f.subject);
  const set = (patch) => setF((cur) => ({ ...cur, ...patch }));

  useEffect(() => {
    if (!subs.data) return;
    setF((cur) => {
      let n = cur;
      if (!n.subject) { const first = subjects.find((s) => s.mine) || subjects[0]; if (!first) return cur; n = { ...n, subject: first.key }; }
      const s = subjects.find((x) => x.key === n.subject);
      if (query.level === undefined && s && s.mine && s.level && !n.level) n = { ...n, level: s.level };
      return n;
    });
  }, [subs.data]);
  const topics = useLoad(() => (f.subject ? qb(`/subjects/${encodeURIComponent(f.subject)}/topics?` + apiQuery({ level: f.level })) : Promise.resolve(null)), [f.subject, f.level]);
  const filter = { subject: f.subject, level: f.level, paper: f.paper, topic: f.topic, scope: f.scope, source: f.source, status: f.status };
  const fkey = JSON.stringify(filter);
  useEffect(() => {
    if (!f.subject) return undefined;
    const ctl = new AbortController();
    setAvail(null);
    const t = setTimeout(() => { api('/api/qb/questions?' + apiQuery({ ...filter, limit: 1 }), { signal: ctl.signal }).then((r) => setAvail(r.total)).catch(() => {}); }, 250);
    return () => { clearTimeout(t); ctl.abort(); };
  }, [fkey]);

  const paper = ((subj && subj.papers) || []).find((p) => p.paper === f.paper);
  const pace = paper && paper.minutes && paper.typical_marks ? Math.round((10 * paper.minutes) / paper.typical_marks) / 10 : null;
  const start = async () => {
    setBusy(true);
    const res = await attempt(() => qb('/practice', { method: 'POST', body: { subject: f.subject, level: f.level || (subj && subj.level) || 'HL', paper: f.paper || undefined, topics: f.topic.length ? f.topic : undefined, scope: f.scope,
      source: f.source.length ? f.source : undefined, status: f.status || undefined, count: f.count, timed: f.timed } }));
    setBusy(false);
    if (res) { if (!res.uids.length) { setAvail(0); return; } onStart({ ...res, subject: f.subject, pace }); }
  };
  if (subs.error) return html`<div class="page"><${ErrorBox} error=${subs.error} retry=${subs.reload} /></div>`;
  return html`<div class=${'page ' + (f.subject ? subjectClass(f.subject) : '')}>
    <div class="page-head"><div class="grow"><a class="small" href="#/questions"><${Icon} name="left" size=${14} /> Questions</a><h1>Practice</h1>
      <div class="sub">A set of questions, one at a time. Answer on paper, check the markscheme, give yourself the marks.</div></div></div>
    ${!subs.data ? html`<${Spinner} />` : html`<div class="card stack" style=${{ maxWidth: '720px' }}>
      <div class="field"><label for="pr-subject">Subject</label><select id="pr-subject" class="input" value=${f.subject} onChange=${(e) => { const s = subjects.find((x) => x.key === e.target.value); set({ subject: e.target.value, topic: [], paper: '', level: (s && s.mine && s.level) || '' }); }}>
        ${subjects.map((s) => html`<option value=${s.key}>${s.name}${s.mine ? '' : ' (not yours)'}</option>`)}</select></div>
      <div class="row wrap">
        <div class="field"><span class="label" id="pr-level">Level</span><div class="seg" role="group" aria-labelledby="pr-level">${[['', 'Any'], ['SL', 'SL'], ['HL', 'HL']].map(([k, n]) => html`<button key=${k} class=${f.level === k ? 'on' : ''} onClick=${() => set({ level: k })}>${n}</button>`)}</div></div>
        <div class="field grow"><label for="pr-paper">Paper</label><select id="pr-paper" class="input" value=${f.paper} onChange=${(e) => set({ paper: e.target.value })}><option value="">Any paper</option>
          ${((subj && subj.papers) || []).map((p) => html`<option value=${p.paper}>${p.label || 'Paper ' + p.paper}</option>`)}</select></div>
      </div>
      <div class="field"><span class="label">Topics</span><div class="row wrap">${f.topic.map((c) => html`<button key=${c} class="chip primary" onClick=${() => set({ topic: f.topic.filter((x) => x !== c) })} aria-label=${'Remove topic ' + c}>${c} <${Icon} name="x" size=${12} /></button>`)}
        <button class="btn sm" disabled=${!topics.data} onClick=${() => setPicking(true)}><${Icon} name="plus" size=${14} /> ${f.topic.length ? 'Change topics' : 'Pick topics'}</button>${f.topic.length ? null : html`<span class="hint">All topics</span>`}</div></div>
      <div class="field"><span class="label" id="pr-count">How many questions</span><div class="seg" role="group" aria-labelledby="pr-count">${COUNTS.map((n) => html`<button key=${n} class=${f.count === n ? 'on' : ''} onClick=${() => set({ count: n })}>${n}</button>`)}</div></div>
      <div class="field"><span class="label" id="pr-status">Which ones</span><div class="seg" role="group" aria-labelledby="pr-status">${STATUS.map(([k, n]) => html`<button key=${k} class=${f.status === k ? 'on' : ''} onClick=${() => set({ status: k })}>${n}</button>`)}</div></div>
      <div class="field"><span class="label" id="pr-source">Source</span><div class="row wrap" role="group" aria-labelledby="pr-source">${SOURCES.map(([k, n]) => html`<label class="switch small" key=${k}><input type="checkbox" checked=${f.source.includes(k)} onChange=${() => set({ source: f.source.includes(k) ? f.source.filter((x) => x !== k) : [...f.source, k] })} /> ${n}</label>`)}</div></div>
      <label class="switch"><input type="checkbox" checked=${f.scope === 'syllabus'} onChange=${(e) => set({ scope: e.target.checked ? 'syllabus' : 'all' })} /> Only my syllabus</label>
      <div class="stack tight"><label class="switch"><input type="checkbox" checked=${f.timed} onChange=${(e) => set({ timed: e.target.checked })} /> Timed, at exam pace</label>
        <div class="hint">${f.timed ? `The clock is set from the marks of the questions you get${pace ? `, about ${pace} min per mark on ${paper.label || 'this paper'}` : ''}. You can pause it. It never stops you mid-question.` : 'Off: a clock counts up so you can see how long you take.'}</div></div>
      <div class="row wrap">
        <button class="btn primary" disabled=${busy || !f.subject || avail === 0} onClick=${start}>${busy ? 'Picking questions…' : html`<${Icon} name="play" size=${16} /> Start`}</button>
        <span class="hint" aria-live="polite">${avail === null ? '' : avail === 0 ? 'No questions match these choices.' : avail < f.count ? `Only ${plural(avail, 'question')} match.` : `${avail.toLocaleString()} questions to pick from.`}</span>
      </div>
    </div>`}
    ${picking && topics.data ? html`<${TopicPicker} units=${topics.data.units} untagged=${topics.data.untagged} selected=${f.topic} onChange=${(t) => set({ topic: t })} onClose=${() => setPicking(false)} />` : null}
  </div>`;
}

function Step({ uid, getSeconds, onSaved, nav }) {
  const { q, error, reload } = useQuestion(uid);
  if (error) return html`<${ErrorBox} error=${error} retry=${reload} />`;
  if (!q) return html`<${Spinner} label="Loading the question" />`;
  return html`<${QuestionView} key=${q.uid} q=${q} mode=${nav.timed ? 'timed' : 'practice'} getSeconds=${getSeconds} onSaved=${(s, m) => onSaved(q, s, m)} nav=${nav} />`;
}

function Runner({ session, onDone }) {
  const timer = useTimer(true);
  const [idx, setIdx] = useState(0);
  const [results, setResults] = useState({}); // uid -> { score, max, seconds, topics }
  const [lap, setLap] = useState(0);
  const total = session.uids.length;
  const limit = session.minutes ? session.minutes * 60000 : null;
  const go = (i) => { setLap(timer.ms()); setIdx(i); window.scrollTo(0, 0); };
  const finish = () => { timer.pause(); onDone({ results, ms: timer.ms() }); };
  useEffect(() => { setListCtx(null); }, []);
  const uid = session.uids[idx];
  const answered = Object.keys(results).length;
  const nav = { timed: !!limit, pos: `${idx + 1} of ${total}`, prev: idx > 0 ? () => go(idx - 1) : null, next: () => (idx + 1 < total ? go(idx + 1) : finish()), nextLabel: idx + 1 < total ? 'Next' : 'Finish' };
  return html`<div class=${'page ' + subjectClass(session.subject)}>
    <div class="page-head"><div class="grow"><h1>Practice</h1><div class="sub">Question ${idx + 1} of ${total} · ${session.total_marks} marks in all</div></div>
      <button class="btn" onClick=${() => { if (!answered || confirm('End this session now? Your marks so far are kept.')) finish(); }}>End session</button></div>
    <div class="card stack qb-sticky"><div class="row wrap"><${TimerView} timer=${timer} limitMs=${limit} label=${limit ? 'Time left' : 'Time so far'} /><span class="grow"></span><span class="muted small tnum">${answered} of ${total} marked</span></div>
      <${Bar} value=${idx + (results[uid] ? 1 : 0)} max=${total} /></div>
    <${Step} key=${uid} uid=${uid} nav=${nav} getSeconds=${() => (timer.ms() - lap) / 1000}
      onSaved=${(q, score, max) => setResults((r) => ({ ...r, [q.uid]: { score, max, topics: q.topics || [], subject: q.subject, seconds: Math.round((timer.ms() - lap) / 1000) } }))} />
  </div>`;
}

function Summary({ session, run, onAgain, onWrong }) {
  const rows = Object.entries(run.results);
  const score = rows.reduce((a, [, r]) => a + r.score, 0);
  const max = rows.reduce((a, [, r]) => a + r.max, 0);
  const wrong = rows.filter(([, r]) => r.score < r.max).map(([u]) => u);
  const skipped = session.uids.length - rows.length;
  const topics = {};
  rows.forEach(([, r]) => r.topics.forEach((t) => { const x = topics[t.code] || (topics[t.code] = { code: t.code, name: t.name, s: 0, m: 0 }); x.s += r.score; x.m += r.max; }));
  const weak = Object.values(topics).filter((t) => t.m && t.s / t.m < 0.7).sort((a, b) => a.s / a.m - b.s / b.m).slice(0, 5);
  const secs = Math.round(run.ms / 1000);
  const perMark = max ? run.ms / 60000 / max : null;
  const examPace = session.minutes && session.total_marks ? session.minutes / session.total_marks : session.pace || null;
  const p = pct(score, max);
  return html`<div class=${'page ' + subjectClass(session.subject)}>
    <div class="page-head"><div class="grow"><h1>How it went</h1><div class="sub">${plural(rows.length, 'question')} marked${skipped ? `, ${skipped} skipped` : ''}.</div></div></div>
    <div class="grid three">
      <div class="card stat"><b>${score} / ${max}</b><span class="muted small">marks (${p}%)</span><${Bar} value=${score} max=${max} tone=${p >= 70 ? 'ok' : p >= 50 ? 'warn' : 'danger'} /></div>
      <div class="card stat"><b>${fmtClock(run.ms)}</b><span class="muted small">time taken${session.minutes ? `, of ${fmtMin(session.minutes)}` : ''}</span></div>
      <div class="card stat"><b>${perMark ? perMark.toFixed(1) + ' min' : '–'}</b><span class="muted small">per mark${examPace ? ` (exam pace ${examPace.toFixed(1)})` : ''}</span></div>
    </div>
    ${perMark && examPace ? html`<div class=${'banner ' + (perMark > examPace * 1.15 ? 'warn' : 'ok')}><${Icon} name="clock" /><div>${perMark > examPace * 1.15 ? 'You were slower than exam pace. Practise a little faster, or leave a hard part and come back to it.' : 'You are at exam pace or quicker. Good.'}</div></div>` : null}
    ${weak.length ? html`<div class="card stack"><div class="card-title"><${Icon} name="target" /><h2>Topics to look at</h2></div>
      <div class="res-list">${weak.map((t) => html`<a class="res" key=${t.code} href=${qhash('browse', { subject: session.subject, topic: t.code })}><span class="res-ico"><${Icon} name="alert" size=${16} /></span>
        <span class="grow"><div class="res-t">${t.code} ${t.name}</div><div class="res-s">${t.s} of ${t.m} marks · see more questions on it</div></span><${Icon} name="right" size=${16} /></a>`)}</div></div>` : null}
    ${rows.length ? html`<div class="banner"><${Icon} name="bulb" /><div class="grow">Does your confidence in these topics still look right? Update it so the plan gives weak topics the time they need.</div>
      <a class="btn sm" href=${'#/subjects/' + encodeURIComponent(session.subject) + '/topics'}>Update confidence</a></div>` : null}
    <div class="row wrap">
      ${wrong.length ? html`<button class="btn primary" onClick=${() => onWrong(wrong)}><${Icon} name="refresh" size=${16} /> Review the ${wrong.length} I did not get full marks on</button>` : null}
      <button class="btn" onClick=${onAgain}>Another set</button><a class="btn ghost" href="#/questions">Back to questions</a>
    </div>
  </div>`;
}

export function Practice({ query }) {
  const [session, setSession] = useState(null);
  const [run, setRun] = useState(null);
  if (!session) return html`<${Setup} query=${query} onStart=${(s) => { setRun(null); setSession(s); }} />`;
  if (run) return html`<${Summary} session=${session} run=${run} onAgain=${() => { setSession(null); setRun(null); }}
    onWrong=${(uids) => { setRun(null); setSession({ ...session, uids, total_marks: Object.entries(run.results).filter(([u]) => uids.includes(u)).reduce((a, [, r]) => a + r.max, 0), minutes: null, pace: null }); }} />`;
  return html`<${Runner} key=${session.uids.join(',')} session=${session} onDone=${setRun} />`;
}
