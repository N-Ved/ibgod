// Questions: exam questions by subject and topic, with markschemes, self-marking, practice, made-up papers and spaced review.
// Pages: home, browse, one question, practice, papers, review. The server side is /api/qb.
import { html, useLoad, Icon, Spinner, ErrorBox, Bar, subjectClass, plural } from './core.js';
import { qb, qhash, Gate, loadSubjects, fmtWhen } from './questions-common.js';
import { Browse } from './questions-browse.js';
import { QuestionPage, Review } from './questions-view.js';
import { Practice } from './questions-practice.js';
import { Papers, PaperView } from './questions-papers.js';

function pctText(s) { return s && s.marks_possible ? Math.round((100 * s.marks_scored) / s.marks_possible) + '%' : null; }

function Home() {
  const { data, error, reload } = useLoad(async () => {
    const subjects = await loadSubjects();
    const mine = subjects.subjects.filter((s) => s.mine);
    const [review, papers, ...stats] = await Promise.all([
      qb('/review').catch(() => null), qb('/papers').catch(() => null), ...mine.map((s) => qb('/stats?subject=' + encodeURIComponent(s.key)).catch(() => null))]);
    return { subjects: subjects.subjects, review, papers, stats: Object.fromEntries(mine.map((s, i) => [s.key, stats[i]])) };
  }, []);
  const head = html`<div class="page-head"><div class="grow"><h1>Questions</h1><div class="sub">Real exam questions for every topic, with the markscheme and a way to track how you did.</div></div>
    <a class="btn" href=${qhash('browse')}><${Icon} name="search" size=${16} /> Browse all</a></div>`;
  if (error) return html`<div class="page">${head}<${ErrorBox} error=${error} retry=${reload} /></div>`;
  if (!data) return html`<div class="page">${head}<${Spinner} label="Loading the question bank" /></div>`;

  const mine = data.subjects.filter((s) => s.mine);
  const due = data.review ? data.review.due.length : 0;
  const papers = data.papers ? data.papers.papers.slice(0, 5) : [];
  return html`<div class="page">
    ${head}
    ${due ? html`<div class="banner"><${Icon} name="refresh" /><div class="grow"><strong>${plural(due, 'question')}</strong> to review today. A short go now is what makes them stick.</div><a class="btn sm primary" href="#/questions/review">Review now</a></div>` : null}

    ${mine.length ? html`<div class="grid three">${mine.map((s) => {
      const st = data.stats[s.key] || {};
      const base = s.current_topics || s.total;
      const acc = pctText(st);
      return html`<div class=${'card subject-card ' + subjectClass(s.key)} key=${s.key}>
        <div class="row"><h3 class="grow"><a class="tile-link" href=${qhash('browse', { subject: s.key, level: s.level || '' })}>${s.name}</a></h3>${s.level ? html`<span class="chip">${s.level}</span>` : null}</div>
        <div class="stat"><b>${base.toLocaleString()}</b><span class="muted small">questions on your syllabus</span></div>
        <${Bar} value=${st.attempted || 0} max=${base} tone="ok" />
        <div class="hint">${st.attempted ? `${st.attempted.toLocaleString()} done${acc ? ' · ' + acc + ' of marks' : ''}` : 'None done yet'}</div>
        <div class="row wrap">
          <a class="tile-action grow" href=${qhash('practice', { subject: s.key })}><${Icon} name="play" size=${16} /> <span class="grow">Practise</span></a>
          <a class="tile-action grow" href=${qhash('papers', { subject: s.key })}><${Icon} name="file" size=${16} /> <span class="grow">Make a paper</span></a>
        </div>
      </div>`; })}</div>` : html`<div class="empty"><h3>No subjects yet</h3><div>Add your subjects and your own questions appear here first.</div><p><a class="btn primary" href="#/setup">Set up your subjects</a></p></div>`}

    <div class="grid two">
      <div class="card stack"><div class="card-title"><${Icon} name="refresh" /><h2>Review</h2></div>
        ${due ? html`<div>${plural(due, 'question')} due${data.review.upcoming ? `, ${data.review.upcoming} more coming up` : ''}.</div><div><a class="btn primary" href="#/questions/review">Start reviewing</a></div>`
          : html`<div class="hint">Nothing due. Questions you get wrong or only partly right come back after 1, 3, 7, 14 and 30 days${data.review && data.review.upcoming ? `; ${data.review.upcoming} are waiting` : ''}.</div>`}
      </div>
      <div class="card stack"><div class="card-title"><${Icon} name="file" /><h2 class="grow">Your papers</h2><a class="btn sm" href=${qhash('papers')}>All papers</a></div>
        ${papers.length ? html`<div class="res-list">${papers.map((p) => html`<a class="res" key=${p.id} href=${'#/questions/papers/' + p.id}>
          <span class="res-ico"><${Icon} name="file" size=${16} /></span>
          <span class="grow"><div class="res-t">${p.title}</div><div class="res-s">${p.total_marks} marks · ${p.minutes} min · ${fmtWhen(p.created)}</div></span>
          ${p.status === 'done' ? html`<span class="chip ok">${p.score}/${p.total_marks}</span>` : html`<span class="chip">not done</span>`}</a>`)}</div>`
          : html`<div class="hint">Make an exam-style paper from any subject, print it, or sit it here against the clock.</div>`}
      </div>
    </div>

    <div class="card stack"><div class="card-title"><h2>All subjects</h2></div>
      <div class="res-list">${data.subjects.map((s) => html`<a class=${'res ' + (s.mine ? subjectClass(s.key) : 's8')} key=${s.key} href=${qhash('browse', { subject: s.key })}>
        <span class="res-ico"><span class="swatch"></span></span>
        <span class="grow"><div class="res-t">${s.name}${s.mine ? html` <span class="chip primary">yours</span>` : null}</div>
          <div class="res-s">${s.total.toLocaleString()} questions${s.sources && (s.sources.dojo || s.sources.village) ? ` · ${((s.sources.dojo || 0) + (s.sources.village || 0)).toLocaleString()} practice` : ''}</div></span>
        <${Icon} name="right" size=${16} /></a>`)}</div>
      ${!data.subjects.length ? html`<div class="hint">No questions yet.</div>` : null}
    </div>
  </div>`;
}

export function Questions({ parts, query }) {
  const sub = parts[1];
  const view = !sub ? html`<${Home} />`
    : sub === 'browse' ? html`<${Browse} key=${JSON.stringify(query)} query=${query} />`
    : sub === 'q' && parts[2] ? html`<${QuestionPage} uid=${parts[2]} />`
    : sub === 'practice' ? html`<${Practice} key=${JSON.stringify(query)} query=${query} />`
    : sub === 'papers' ? (parts[2] ? html`<${PaperView} key=${parts[2]} id=${parts[2]} />` : html`<${Papers} key=${JSON.stringify(query)} query=${query} />`)
    : sub === 'review' ? html`<${Review} query=${query} />`
    : html`<div class="page"><div class="empty"><h3>Page not found</h3><a href="#/questions">Back to questions</a></div></div>`;
  return html`<${Gate}>${view}<//>`;
}
