// Questions: the question viewer (used on its own, in practice and in review) and the spaced review page.
import { html, useState, useLoad, attempt, go, Icon, Spinner, ErrorBox, subjectClass, plural } from './core.js';
import { qb, qhash, qlink, QContent, ScorePick, QRow, loadSubjects, subjName, useKeys, getListCtx, moreOfList, isDojo, levelLabel, fmtSession, fmtWhen, marksLabel } from './questions-common.js';

export function useQuestion(uid) {
  const r = useLoad(() => Promise.all([qb('/questions/' + encodeURIComponent(uid)), loadSubjects().catch(() => null)]).then(([q]) => q), [uid]);
  return { ...r, q: r.data && r.data.uid === uid ? r.data : null };
}

export function QMeta({ q, link = true }) {
  const topic = (t) => (link ? html`<a class="chip" key=${t.code} href=${qhash('browse', { subject: q.subject, topic: t.code })} title="Questions on this topic">${t.code}${t.name ? ' ' + t.name : ''}</a>` : html`<span class="chip" key=${t.code}>${t.code} ${t.name}</span>`);
  return html`<div class="qb-chips">
    <span class="chip"><span class="swatch"></span> ${subjName(q)}</span>
    ${q.level ? html`<span class="chip">${levelLabel(q.level)}</span>` : null}
    ${q.paper ? html`<span class="chip">Paper ${q.paper}</span>` : null}
    ${q.marks ? html`<span class="chip primary">${marksLabel(q.marks)}</span>` : null}
    ${q.calculator === true ? html`<span class="chip">Calculator</span>` : q.calculator === false ? html`<span class="chip">No calculator</span>` : null}
    ${fmtSession(q.session, q.year) ? html`<span class="chip">${fmtSession(q.session, q.year)}</span>` : null}
    ${(q.topics || []).map(topic)}
    ${q.source_label ? html`<span class="chip">${q.source_label}</span>` : null}
    ${q.legacy ? html`<span class="chip warn" title="From a syllabus that has since changed. The topic may no longer be examined.">older syllabus</span>` : null}
    ${q.images_missing ? html`<span class="chip warn" title="Some pictures from this question were not saved.">pictures missing</span>` : null}
  </div>`;
}

/**
 * One question: the text, the markscheme on request, then marking yourself.
 *   mode      'practice' | 'timed' | 'paper' (sent with the attempt)
 *   getSeconds  () => seconds spent on this question
 *   onSaved   (score, max) after an attempt is stored
 *   nav       { prev, next, pos } optional
 * Give it key=${q.uid} so it starts fresh for every question.
 */
export function QuestionView({ q, mode = 'practice', getSeconds, onSaved, nav, children }) {
  const [shown, setShown] = useState(false);
  const [er, setEr] = useState(false);
  const [saved, setSaved] = useState(null);
  const [busy, setBusy] = useState(false);
  const [flag, setFlag] = useState(!!q.flagged);
  const max = q.marks || 1;
  const dojo = isDojo(q);
  const simple = q.mcq || max <= 1;

  const pick = async (score) => {
    if (busy) return;
    setBusy(true);
    const res = await attempt(() => qb('/attempts', { method: 'POST', body: { uid: q.uid, score, max, seconds: getSeconds ? Math.max(0, Math.round(getSeconds())) : undefined, mode } }));
    setBusy(false);
    if (!res) return;
    setSaved({ score, due: res.review_due });
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); // so the next Space does not press the same button
    if (onSaved) onSaved(score, max, res);
  };
  const toggleFlag = async () => {
    const next = !flag;
    setFlag(next);
    const res = await attempt(() => qb('/flags', { method: 'POST', body: { uid: q.uid, flagged: next } }));
    if (!res) setFlag(!next);
  };
  const digit = (d) => () => {
    if (!shown || busy || max > 20) return false;
    if (simple) { if (d === 1) { pick(max); return true; } if (d === 0) { pick(0); return true; } return false; }
    if (d > max) return false;
    pick(d); return true;
  };
  useKeys({
    ArrowRight: () => (nav && nav.next ? (nav.next(), true) : false), j: () => (nav && nav.next ? (nav.next(), true) : false),
    ArrowLeft: () => (nav && nav.prev ? (nav.prev(), true) : false), k: () => (nav && nav.prev ? (nav.prev(), true) : false),
    ' ': () => { setShown((s) => !s); return true; },
    e: () => { if (!q.er_html) return false; setShown(true); setEr((s) => !s); return true; },
    f: () => { toggleFlag(); return true; },
    ...Object.fromEntries([0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((d) => [String(d), digit(d)])),
  });

  const parts = (q.parts || []).length > 1;
  const tried = (q.attempts || []).slice(0, 4);
  return html`<div class=${'stack ' + subjectClass(q.subject)}>
    ${q.incomplete ? html`<div class="banner warn"><${Icon} name="alert" /><div>Some parts of this question are missing from the source files.</div></div>` : null}
    <div class="card qb-card stack">
      <div class="row top">
        <div class="grow stack tight"><h2 class="qb-ref">${q.ref}</h2><${QMeta} q=${q} /></div>
        <button class=${'btn ghost icon' + (flag ? ' qb-flagged' : '')} aria-pressed=${flag} aria-label=${flag ? 'Remove flag' : 'Flag this question'} title="Flag (F)" onClick=${toggleFlag}><${Icon} name="flag" /></button>
      </div>
      <${QContent} html=${q.q_html} dojo=${dojo} />
      ${q.command_terms && q.command_terms.length ? html`<div class="hint">Command terms: ${q.command_terms.join(', ')}</div>` : null}
    </div>

    <div class="row wrap">
      <button class=${'btn' + (shown ? '' : ' primary')} aria-expanded=${shown} onClick=${() => setShown(!shown)}><${Icon} name=${shown ? 'x' : 'check'} size=${16} /> ${shown ? 'Hide markscheme' : 'Show markscheme'}</button>
      ${q.er_html ? html`<button class="btn" aria-expanded=${er} onClick=${() => { setShown(true); setEr(!er); }}>${er ? 'Hide examiner report' : 'Examiner report'}</button>` : null}
      <span class="hint grow right">Space shows the markscheme</span>
    </div>

    ${shown ? html`<div class="card qb-card qb-ms-card">
      <div class="card-title"><${Icon} name="check" /><h2>Markscheme</h2></div>
      ${q.ms_html ? html`<${QContent} html=${q.ms_html} dojo=${dojo} className="qb-ms" />` : html`<div class="hint">There is no markscheme for this question.</div>`}
    </div>` : null}
    ${shown && er && q.er_html ? html`<div class="card qb-card"><div class="card-title"><${Icon} name="file" /><h2>Examiner report</h2></div><${QContent} html=${q.er_html} dojo=${dojo} /></div>` : null}

    ${shown ? html`<div class="card stack">
      <div class="card-title"><${Icon} name="target" /><h2>${simple ? 'Was your answer right?' : `How many of the ${max} marks did you earn?`}</h2></div>
      <${ScorePick} max=${max} mcq=${simple} value=${saved ? saved.score : null} disabled=${busy} onPick=${pick} />
      ${saved ? html`<div class=${'inline-note'}><${Icon} name="check" size=${16} /><span class="grow">Saved: ${saved.score} of ${max}.${saved.score < max ? (saved.due ? ' It will come back in your review list.' : '') : ' Full marks.'} Pick again to change it.</span></div>`
        : html`<div class="hint">${parts ? 'Mark each part against the markscheme, then add them up. ' : ''}Be strict: only give marks the markscheme gives. Keys: ${simple ? '1 right, 0 wrong' : `0 to ${Math.min(9, max)}`}.</div>`}
    </div>` : null}

    ${children || null}
    ${nav ? html`<div class="row qb-nav">
      <button class="btn" disabled=${!nav.prev} onClick=${() => nav.prev && nav.prev()}><${Icon} name="left" size=${16} /> Previous</button>
      <span class="grow center muted small">${nav.pos || ''}</span>
      <button class=${'btn' + (saved && nav.next ? ' primary' : '')} disabled=${!nav.next} onClick=${() => nav.next && nav.next()}>${nav.nextLabel || 'Next'} <${Icon} name="right" size=${16} /></button>
    </div>` : null}
    ${tried.length ? html`<div class="hint">Your earlier tries: ${tried.map((a, i) => html`${i ? ' · ' : ''}${a.score}/${a.max} ${fmtWhen(a.at)}`)}</div>` : null}
    <div class="hint center">Keys: ← → or J K to move, Space for the markscheme, F to flag.</div>
  </div>`;
}

// ───────── a single question, opened from a list ─────────
export function QuestionPage({ uid }) {
  const { q, error, reload } = useQuestion(uid);
  const [moving, setMoving] = useState(false);
  const ctx = getListCtx();
  const i = ctx ? ctx.uids.indexOf(uid) : -1;
  const back = (ctx && i >= 0 && ctx.back) || (q ? qhash('browse', { subject: q.subject }) : '#/questions');
  const open = (u) => go(qlink(u));
  const next = ctx && i >= 0 && !moving ? (i + 1 < ctx.uids.length ? () => open(ctx.uids[i + 1]) : (ctx.start || 0) + ctx.uids.length < ctx.total ? async () => { setMoving(true); const ok = await attempt(() => moreOfList()); setMoving(false); if (ok && ctx.uids[i + 1]) open(ctx.uids[i + 1]); } : null) : null;
  const prev = ctx && i > 0 ? () => open(ctx.uids[i - 1]) : null;
  return html`<div class="page">
    <div class="page-head"><div class="grow"><a class="small" href=${back}><${Icon} name="left" size=${14} /> ${ctx && i >= 0 ? ctx.label || 'Back to the list' : 'All questions'}</a>
      <h1>${q ? subjName(q) : 'Question'}</h1></div></div>
    ${error ? html`<${ErrorBox} error=${error} retry=${reload} />` : !q ? html`<${Spinner} label="Loading the question" />`
      : html`<${QuestionView} key=${q.uid} q=${q} mode="practice" nav=${ctx && i >= 0 ? { prev, next, pos: `${(ctx.start || 0) + i + 1} of ${ctx.total.toLocaleString()}` } : null} />`}
  </div>`;
}

// ───────── spaced review ─────────
export function Review({ query }) {
  const [subject, setSubject] = useState(query.subject || '');
  const [idx, setIdx] = useState(null);
  const [done, setDone] = useState([]); // scores given in this run
  const all = useLoad(() => Promise.all([qb('/review'), loadSubjects().catch(() => null)]).then(([r]) => r), []);
  const due = all.data ? all.data.due : [];
  const shown = subject ? due.filter((d) => d.subject === subject) : due;
  const per = {};
  due.forEach((d) => { per[d.subject] = (per[d.subject] || { n: 0, name: subjName(d) }); per[d.subject].n++; });
  const start = () => { setIdx(0); setDone([]); };
  if (all.error) return html`<div class="page"><${ErrorBox} error=${all.error} retry=${all.reload} /></div>`;
  if (!all.data) return html`<div class="page"><${Spinner} label="Looking for questions to review" /></div>`;

  if (idx !== null) {
    const item = shown[idx];
    return html`<div class="page">
      <div class="page-head"><div class="grow"><a class="small" href="#/questions/review" onClick=${(e) => { e.preventDefault(); setIdx(null); all.reload(); }}><${Icon} name="left" size=${14} /> Stop reviewing</a><h1>Review</h1>
        <div class="sub">${item ? `Question ${idx + 1} of ${shown.length}` : 'Finished'}</div></div></div>
      ${item ? html`<${ReviewOne} key=${item.uid} uid=${item.uid} pos=${`${idx + 1} of ${shown.length}`} last=${idx + 1 >= shown.length}
        onSaved=${(s, m) => setDone((d) => [...d, { uid: item.uid, s, m }])} onNext=${() => setIdx(idx + 1)} onPrev=${idx > 0 ? () => setIdx(idx - 1) : null} />`
      : html`<div class="card stack center">
        <h2>Review finished</h2>
        <div>You marked ${plural(done.length, 'question')}${done.length ? ` and got ${done.filter((d) => d.s >= d.m).length} fully right` : ''}.</div>
        <div class="hint">Questions you got fully right graduate. The rest come back at growing gaps: 1, 3, 7, 14, then 30 days.</div>
        <div class="row" style=${{ justifyContent: 'center' }}><a class="btn" href="#/questions">Back to questions</a></div></div>`}
    </div>`;
  }
  return html`<div class="page">
    <div class="page-head"><div class="grow"><a class="small" href="#/questions"><${Icon} name="left" size=${14} /> Questions</a><h1>Review</h1>
      <div class="sub">Questions you got wrong or only part right come back at 1, 3, 7, 14 and 30 days. Full marks and it is done.</div></div></div>
    ${!due.length ? html`<div class="empty"><h3>Nothing to review</h3><div>${all.data.upcoming ? `${plural(all.data.upcoming, 'question')} will be due soon.` : 'Questions you get wrong or only partly right will show up here.'}</div>
      <p><a class="btn" href="#/questions">Practise some questions</a></p></div>` : html`
      <div class="card stack">
        <div class="row wrap"><h2 class="grow">${plural(shown.length, 'question')} due</h2>${all.data.upcoming ? html`<span class="muted small">${all.data.upcoming} more coming up</span>` : null}</div>
        ${Object.keys(per).length > 1 ? html`<div class="row wrap"><div class="seg" role="group" aria-label="Subject">
          <button class=${subject === '' ? 'on' : ''} onClick=${() => setSubject('')}>All ${due.length}</button>
          ${Object.entries(per).map(([k, v]) => html`<button key=${k} class=${subject === k ? 'on' : ''} onClick=${() => setSubject(k)}>${v.name} ${v.n}</button>`)}</div></div>` : null}
        <div class="row"><button class="btn primary" onClick=${start}><${Icon} name="play" size=${16} /> Start reviewing</button></div>
      </div>
      <div class="res-list">${shown.map((d) => html`<${QRow} key=${d.uid} item=${d} showSubject=${true} />`)}</div>`}
  </div>`;
}

function ReviewOne({ uid, onSaved, onNext, onPrev, pos, last }) {
  const { q, error, reload } = useQuestion(uid);
  if (error) return html`<${ErrorBox} error=${error} retry=${reload} />`;
  if (!q) return html`<${Spinner} label="Loading the question" />`;
  return html`<${QuestionView} key=${q.uid} q=${q} mode="practice" onSaved=${onSaved} nav=${{ prev: onPrev, next: onNext, pos, nextLabel: last ? 'Finish' : 'Next' }} />`;
}
