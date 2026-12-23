"""Question bank, server side: reads qbank.db (built offline by app.qbank_build, never written here), decides who may see
which question, and builds practice sets and practice papers. HTTP lives in qbank_api.py.

Identity: question ids change on every rebuild, so everything a student saves is keyed on `uid` ("physics|22M.2.SL.TZ1.1").

Index   one in-memory summary of the whole bank (no html, ~20k small objects), rebuilt when the file changes
        (key = inode, mtime, size). Filters, counts and paper statistics run on it, so list queries take milliseconds.
Access  a question is visible to a user when at least one of its sources is visible: an 'ibqb' page whose library path passes
        access.policy(user).visible() (and is not hidden by an admin), or a 'pestle'/'dojo'/'village' page when the user can open that app.
        The visible set is cached per user (about 3 minutes, and dropped at once when FileBrowser's rules change or the bank is rebuilt).
Papers  see generate(): the target size comes from the catalogue ("80 marks", "1A: 40 multiple-choice") because the bank holds
        only part of many real papers, so totals measured from it are too small; measured totals are kept for the report.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from . import access, apps, catalog, config, db

NOT_BUILT = "The question bank has not been built yet."
SRC_BIT = {"ibqb": 1, "pestle": 2, "dojo": 4, "village": 8}
BIT_SRC = {v: k for k, v in SRC_BIT.items()}
VIS_TTL = 180
REVIEW_DAYS = (1, 3, 7, 14, 30)
ORD = {"4": "4th", "5": "5th", "6": "6th"}
OPTION_NAMES = {"ca": "calculus", "dm": "discrete mathematics", "sp": "statistics and probability", "sr": "sets, relations and groups", "srg": "sets, relations and groups"}
DATA_BOOKLET = {"physics": "data booklet", "chemistry": "data booklet", "biology": "data booklet", "math_aa": "formula booklet", "math_ai": "formula booklet"}
CALC_DEFAULT = {"science": True, "math": True}  # when the catalogue text does not say
CALC_NO = {"history", "psychology", "digital_society", "lang_a_ll", "lang_a_lit"}


def now() -> datetime:  # tests replace this
    return datetime.now().replace(microsecond=0)


def now_iso() -> str:
    return now().isoformat(timespec="seconds")


class NotBuilt(Exception):
    pass


def squash(s: str) -> str:
    return re.sub(r"[\W_]+", "", (s or "").lower())


# ───────────────────────────── the index ─────────────────────────────
class Meta:
    __slots__ = ("id", "uid", "family", "subject", "syllabus", "level", "paper", "pnum", "section", "session", "year", "tz", "qnum", "ref", "marks", "mcq",
                 "calc", "cts", "miss", "edition", "topics", "snip", "h", "inc")


class Index:
    def __init__(self, sig, built_at):
        self.sig = sig
        self.built_at = built_at
        self.by_id: dict[int, Meta] = {}
        self.by_uid: dict[str, Meta] = {}
        self.by_subject: dict[str, list[Meta]] = defaultdict(list)
        self.sources: list[tuple] = []  # (qid, path, root, source, edition)
        self.img_q: dict[int, list[int]] = defaultdict(list)  # image id -> question ids that show it
        self.near: dict[int, set[int]] = defaultdict(set)
        self.has_fts = False
        self.has_inc = False
        self.groups: dict[tuple, list[tuple]] = defaultdict(list)  # (subject, family, session, tz, paper, level) -> [(marks, qnum, section, mcq)]
        self.sources_present: set[str] = set()
        self.cache: dict = {}  # derived, per-build (paper info, current-topic sets ...)
        self.lock = threading.Lock()


_ix: Index | None = None
_ix_lock = threading.Lock()
IMG_RE = re.compile(r"/api/qb/img/(\d+)")


def _sig() -> tuple | None:
    try:
        st = os.stat(config.QBANK_PATH)
    except OSError:
        return None
    return (str(config.QBANK_PATH), st.st_ino, st.st_mtime_ns, st.st_size)


def connect() -> sqlite3.Connection:
    """A fresh read-only connection (immutable: no locks, no journal)."""
    if not os.path.exists(config.QBANK_PATH):
        raise NotBuilt(NOT_BUILT)
    con = sqlite3.connect(f"file:{config.QBANK_PATH}?mode=ro&immutable=1", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def index() -> Index:
    """The current index; reloads by itself when qbank.db was replaced."""
    global _ix
    sig = _sig()
    if sig is None:
        raise NotBuilt(NOT_BUILT)
    ix = _ix
    if ix is not None and ix.sig == sig:
        return ix
    with _ix_lock:
        if _ix is not None and _ix.sig == sig:
            return _ix
        for attempt in range(3):
            try:
                _ix = _load(sig)
                break
            except sqlite3.DatabaseError:
                if attempt == 2:
                    raise NotBuilt(NOT_BUILT)
                time.sleep(0.5)
                sig = _sig() or sig
        return _ix


def _load(sig) -> Index:
    con = connect()
    try:
        info = {r[0]: r[1] for r in con.execute("SELECT key, value FROM build_info")}
        ix = Index(sig, info.get("built_at"))
        qcols = {r[1] for r in con.execute("PRAGMA table_info(question_sources)")}
        ix.has_inc = "incomplete" in {r[1] for r in con.execute("PRAGMA table_info(questions)")}
        inc_sql = "incomplete" if ix.has_inc else "0"
        for r in con.execute("SELECT id, uid, family, subject, syllabus, level, paper, section, session, year, tz, qnum, ref, marks, mcq, calculator, command_terms, "
                             f"images_missing, edition, substr(text,1,400), {inc_sql} FROM questions"):
            m = Meta()
            (m.id, m.uid, m.family, m.subject, m.syllabus, m.level, m.paper, m.section, m.session, m.year, m.tz, m.qnum, m.ref, m.marks, m.mcq, m.calc,
             cts, m.miss, m.edition, text, inc) = tuple(r)
            m.inc = bool(inc)
            m.paper = m.paper or ""
            pm = re.match(r"\d+", m.paper)
            m.pnum = pm.group(0) if pm else ""
            try:
                m.cts = tuple(c.lower() for c in json.loads(cts or "[]"))
            except ValueError:
                m.cts = ()
            m.topics = ()
            t = re.sub(r"\s+", " ", text or "").strip()
            m.snip = t[:160] + ("…" if len(t) > 160 else "")
            m.h = hashlib.sha1(squash(text)[:300].encode()).hexdigest()[:16]
            ix.by_id[m.id] = m
            ix.by_uid[m.uid] = m
            ix.by_subject[m.subject].append(m)
        tops: dict[int, list[str]] = defaultdict(list)
        for qid, code in con.execute("SELECT question_id, code FROM question_topics ORDER BY code"):
            tops[qid].append(code)
        for qid, codes in tops.items():
            if qid in ix.by_id:
                ix.by_id[qid].topics = tuple(codes)
        src_sql = "source" if "source" in qcols else "'ibqb'"
        for qid, path, root, source, edition in con.execute(f"SELECT question_id, path, root, {src_sql}, edition FROM question_sources"):
            if qid in ix.by_id and source in SRC_BIT:
                ix.sources.append((qid, path, root, source, edition))
                ix.sources_present.add(source)
        for qid, a, b, c in con.execute("SELECT id, q_html, ms_html, er_html FROM questions"):
            for h in (a, b, c):
                if h and "/api/qb/img/" in h:
                    for i in IMG_RE.findall(h):
                        ix.img_q[int(i)].append(qid)
        try:
            for a, b in con.execute("SELECT a, b FROM near_dupes"):
                ix.near[a].add(b)
                ix.near[b].add(a)
        except sqlite3.Error:
            pass
        ix.has_fts = bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='qfts'").fetchone())
    finally:
        con.close()
    for lst in ix.by_subject.values():
        lst.sort(key=lambda m: m.id)
    for m in ix.by_id.values():  # real-paper groups, for the paper statistics (SLHL questions sit in both the SL and the HL paper)
        if m.family.startswith("village:"):
            continue   # Revision Village practice questions are not parts of any real paper
        for lv in (("HL", "SL") if m.level == "SLHL" else (m.level,)):
            ix.groups[(m.subject, m.family, m.session, m.tz, m.paper, lv)].append((m.marks or 0, m.qnum, m.section, m.mcq))
    return ix


# ───────────────────────────── catalogue helpers ─────────────────────────────
def subj(key: str) -> dict | None:
    return catalog.get_subject(key)


def topic_list(key: str, level: str | None = None) -> list[dict]:
    s = subj(key)
    out = []
    for u in (s["units"] if s else []):
        for t in u["topics"]:
            if level == "SL" and t.get("hl_only"):
                continue
            out.append({"code": t["code"], "name": t["name"], "hl_only": bool(t.get("hl_only")), "unit": u["code"]})
    return out


def topic_names(ix: Index, key: str) -> dict[str, str]:
    k = ("tnames", key)
    if k not in ix.cache:
        ix.cache[k] = {t["code"]: t["name"] for t in topic_list(key)}
    return ix.cache[k]


def topic_order(ix: Index, key: str) -> dict[str, int]:
    k = ("torder", key)
    if k not in ix.cache:
        ix.cache[k] = {t["code"]: i for i, t in enumerate(topic_list(key))}
    return ix.cache[k]


def current_codes(ix: Index, key: str, level: str) -> frozenset:
    k = ("cur", key, level)
    if k not in ix.cache:
        ix.cache[k] = frozenset(t["code"] for t in topic_list(key, level))
    return ix.cache[k]


def exam_papers(key: str, level: str) -> list[dict]:
    s = subj(key)
    return [a for a in ((s or {}).get("assessment", {}).get(level) or []) if a.get("kind") == "exam"]


def paper_allowed(key: str, level: str, paper: str) -> bool:
    """Is this paper type offered at this level? The paper number must be in the catalogue's assessment for that level, so HL-only papers
    (Paper 3 in maths, HL extension papers) are not offered to SL students and old-syllabus papers that no longer exist are not offered at all."""
    exams = exam_papers(key, level)
    if not exams:
        return True
    num = re.match(r"\d+", paper or "")
    return bool(num) and any(e["name"] == f"Paper {num.group(0)}" for e in exams)


def cat_entry(key: str, level: str, paper: str) -> dict | None:
    num = re.match(r"\d+", paper or "")
    for e in exam_papers(key, level):
        if num and e["name"] == f"Paper {num.group(0)}":
            return e
    return None


def cat_marks(detail: str, paper: str) -> tuple[int | None, int | None]:
    """(marks of this paper type, marks of the whole catalogue paper) read from the catalogue text. (None, None) when it states none."""
    d = detail or ""
    m1a = re.search(r"1A:?\s*(\d+)\s*multiple", d)
    m1b = re.search(r"1B:.*?\((\d+)\s*marks\)", d)
    if m1a:
        a, b = int(m1a.group(1)), int(m1b.group(1)) if m1b else 0
        if paper == "1B":
            return (b or None), a + b
        if paper in ("1", "1A"):
            return a, a + b
        return None, a + b
    mc = re.search(r"(\d+)\s*multiple-choice", d)
    if mc and paper.startswith("1"):
        return int(mc.group(1)), int(mc.group(1))
    m = re.search(r"\(([\d\s+]+)\s*marks\)", d)
    if m:
        t = sum(int(x) for x in re.findall(r"\d+", m.group(1)))
        return t, t
    m = re.search(r"(\d+)\s*marks", d)
    if m:
        return int(m.group(1)), int(m.group(1))
    return None, None


def cat_calculator(key: str, level: str, paper: str) -> bool | None:
    e = cat_entry(key, level, paper)
    d = (e or {}).get("detail") or ""
    if re.search(r"no calculator", d, re.I):
        return False
    if re.search(r"calculator", d, re.I):
        return True
    s = subj(key) or {}
    if key in CALC_NO:
        return False
    return CALC_DEFAULT.get(s.get("family"))


def paper_label(paper: str, mcq: bool) -> str:
    m = re.fullmatch(r"(\d)([A-Za-z]+)(\d?)", paper or "")
    if paper in ("1A", "1B"):
        return f"Paper {paper} ({'multiple choice' if paper == '1A' else 'data-based'})"
    if m and m.group(2) == "op":
        return f"Paper {m.group(1)} · option {m.group(3)}"
    if m and m.group(2) == "s":
        return f"Paper {m.group(1)} · prescribed subject {m.group(3)}"
    if m and m.group(2) in OPTION_NAMES:
        return f"Paper {m.group(1)} · {OPTION_NAMES[m.group(2)]}"
    return f"Paper {paper}" + (" (multiple choice)" if mcq else "")


# ───────────────────────────── paper statistics ─────────────────────────────
def _complete(rows: list[tuple]) -> bool:
    """A real paper held whole: question numbers are exactly 1..N (no gaps), so its mark total is the real one."""
    nums = []
    for _, qn, _, _ in rows:
        if not (qn or "").isdigit():
            return False
        nums.append(int(qn))
    return sorted(nums) == list(range(1, len(nums) + 1))


def measured(ix: Index, key: str, level: str, paper: str) -> dict:
    """What the bank itself says about real papers of this type (complete papers only)."""
    k = ("meas", key, level, paper)
    if k in ix.cache:
        return ix.cache[k]
    totals, counts, fracs, all_totals = Counter(), [], [], []
    n_all = 0
    for (s, fam, ses, tz, p, lv), rows in ix.groups.items():
        if s != key or p != paper or lv != level:
            continue
        n_all += 1
        all_totals.append(sum(r[0] for r in rows))
        if not _complete(rows):
            continue
        tot = sum(r[0] for r in rows)
        totals[tot] += 1
        counts.append((tot, len(rows)))
        a = sum(r[0] for r in rows if r[2] == "A")
        b = sum(r[0] for r in rows if r[2] == "B")
        if a and b:
            fracs.append((tot, a / (a + b)))
    out = {"groups": n_all, "complete": sum(totals.values()), "totals": totals, "counts": counts, "fracs": fracs, "all": sorted(all_totals)}
    ix.cache[k] = out
    return out


def _median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else None


def paper_info(ix: Index, key: str, level: str, paper: str) -> dict:
    """Typical real size of this paper type. total: marks; n: number of questions; split_a: share of the marks in section A (maths);
    mpm: minutes per mark; source says where `total` came from."""
    k = ("pinfo", key, level, paper)
    if k in ix.cache:
        return ix.cache[k]
    ent = cat_entry(key, level, paper)
    typ, full = cat_marks((ent or {}).get("detail"), paper)
    ms = measured(ix, key, level, paper)
    data_total = None
    if ms["totals"]:
        lo = (typ or 0) * 0.9
        hi = (typ or 10 ** 6) * 1.5
        cands = {t: c for t, c in ms["totals"].items() if lo <= t <= hi}
        if cands:
            data_total = sorted(cands.items(), key=lambda x: (-x[1], abs(x[0] - (typ or x[0])), -x[0]))[0][0]
    total, source = (typ, "catalogue") if typ else ((data_total, "measured") if data_total else (None, "unknown"))
    if not total and len(ms["all"]) >= 2:  # nothing stated and no whole paper held: the upper quartile of the partial ones
        total, source = ms["all"][(len(ms["all"]) * 3) // 4], "estimate"
    mcq_pool = [m for m in ix.by_subject.get(key, []) if m.paper == paper]
    mcq = bool(mcq_pool) and sum(1 for m in mcq_pool if m.mcq) * 2 > len(mcq_pool)
    n = None
    if total:
        near = [c for t, c in ms["counts"] if 0.75 * total <= t <= 1.25 * total]
        n = _median(near)
        if mcq:
            n = total
        elif not n:
            ms_marks = [m.marks for m in mcq_pool if m.marks]
            med = _median(ms_marks) or 1
            n = max(1, round(total / med))
    near_f = [f for t, f in ms["fracs"] if total and 0.75 * total <= t <= 1.25 * total] or [f for _, f in ms["fracs"]]
    split_a = _median(near_f)
    minutes_cat = (ent or {}).get("minutes")
    denom = full or total
    mpm = (minutes_cat / denom) if (minutes_cat and denom) else None
    calc = cat_calculator(key, level, paper)
    out = {"total": total, "n": n, "split_a": split_a, "mpm": mpm, "source": source, "catalogue_total": typ, "measured_total": data_total,
           "complete_papers": ms["complete"], "papers_seen": ms["groups"], "mcq": mcq, "calculator": calc, "catalogue_minutes": minutes_cat, "catalogue_full_marks": full}
    ix.cache[k] = out
    return out


def minutes_per_mark(ix: Index, key: str, level: str, paper: str) -> float:
    return paper_info(ix, key, level, paper)["mpm"] or 1.2


# ───────────────────────────── who may see what ─────────────────────────────
class View:
    """One user's visible questions: qid -> bit mask of the visible sources."""
    __slots__ = ("vis", "stamp", "pol", "apps", "username", "made")


_views: dict[str, View] = {}
_views_lock = threading.Lock()


def _hidden_paths() -> set:
    with db.ro() as con:
        return {r[0] for r in con.execute("SELECT path FROM resource_overrides WHERE hidden=1")}


def _root_uniform(pol, root: str, hidden: set) -> bool | None:
    """True/False when every path below `root` gets the same answer from this policy; None when a rule or override cuts through it."""
    up = access._under
    inside = lambda p: p != root and up(p, root)
    if pol.scope and inside(pol.scope):
        return None
    for deny, exc in pol.denies:
        if inside(deny) or any(inside(e) or e == root for e in exc):
            return None
    if pol.default_deny and any(inside(a) for a in pol.allows):
        return None
    if any(inside(h) or h == root for h in hidden):
        return None
    return bool(pol.visible(root + "/x.html"))


def view_for(ix: Index, username: str, cookie: str) -> View:
    user = username.lower()
    pol = access.policy(user)
    with _views_lock:
        v = _views.get(user)
    if v and v.stamp == ix.sig and v.pol is pol and time.time() - v.made < VIS_TTL:
        return v
    hidden = _hidden_paths()
    app_keys: set[str] = set()
    if ix.sources_present - {"ibqb"}:
        app_keys = {a["key"] for a in apps.for_user(user, cookie)}
    uniform: dict[str, bool | None] = {}
    vis: dict[int, int] = {}
    for qid, path, root, source, edition in ix.sources:
        if source == "ibqb":
            ok = uniform.get(root, 0)
            if ok == 0:
                ok = uniform[root] = _root_uniform(pol, root, hidden)
            if ok is None:
                ok = path not in hidden and pol.visible(path)
        else:
            ok = source in app_keys
        if ok:
            vis[qid] = vis.get(qid, 0) | SRC_BIT[source]
    v = View()
    v.vis, v.stamp, v.pol, v.apps, v.username, v.made = vis, ix.sig, pol, app_keys, user, time.time()
    with _views_lock:
        if len(_views) > 300:
            _views.clear()
        _views[user] = v
    return v


def visible_source_rows(ix: Index, v: View, qid: int) -> list[tuple]:
    """The source rows of one question that this user may see (used for labels only)."""
    by_q = ix.cache.get("src_by_q")
    if by_q is None:
        by_q = defaultdict(list)
        for row in ix.sources:
            by_q[row[0]].append(row)
        ix.cache["src_by_q"] = by_q
    pol, hidden = v.pol, _hidden_paths()
    return [r for r in by_q.get(qid, []) if (r[3] == "ibqb" and r[1] not in hidden and pol.visible(r[1])) or (r[3] != "ibqb" and r[3] in v.apps)]


def source_label(source: str, edition: str | None) -> str:
    if source == "ibqb":
        return f"IB Questionbank, {ORD.get(str(edition), str(edition) + 'th')} edition" if edition else "IB Questionbank"
    return {"pestle": "Mortar & Pestle", "dojo": "RevisionDojo", "village": "Revision Village"}.get(source, "Question bank")


def source_of(m: Meta) -> str:
    """Where the kept content of this question comes from: ibqb, pestle, dojo or village."""
    return m.edition if m.edition in ("pestle", "dojo", "village") else "ibqb"


def short_source(m: Meta, mask: int) -> str:
    if mask & 1:
        return f"IB past paper {m.year}" if m.year else "IB past paper"
    if mask & 2:
        return "Mortar & Pestle practice"
    if mask & 4:
        return "RevisionDojo practice"
    return "Revision Village practice"


# ───────────────────────────── student state ─────────────────────────────
def attempts_of(username: str) -> dict[str, list[tuple]]:
    """uid -> [(score, max, at, mode, id)] oldest first."""
    out: dict[str, list[tuple]] = defaultdict(list)
    with db.ro() as con:
        for r in con.execute("SELECT uid, score, max, at, mode, id FROM qb_attempts WHERE username=? ORDER BY at, id", (username,)):
            out[r[0]].append((r[1], r[2], r[3], r[4], r[5]))
    return out


def flags_of(username: str) -> set[str]:
    with db.ro() as con:
        return {r[0] for r in con.execute("SELECT uid FROM qb_flags WHERE username=?", (username,))}


def status_of(att: list[tuple] | None) -> str | None:
    if not att:
        return None
    s, mx = att[-1][0], att[-1][1]
    return "right" if s >= mx else ("wrong" if s <= 0 else "partial")


def review_state(att: list[tuple]) -> dict | None:
    """Spaced review of one question from its attempts (oldest first). A miss (wrong or partial) puts it in the queue, due 1 day later.
    An attempt made at or after the due time is a review: if it is still not full marks the question moves one step along
    1, 3, 7, 14, 30 days (30 repeats); full marks takes it out. Attempts made before the due time change nothing unless they are full marks.
    Returns None when it is not in the queue, else {due, stage}."""
    stage = due = None
    for score, mx, at, _mode, _id in att:
        when = datetime.fromisoformat(at)
        if score >= mx:
            stage = due = None
        elif stage is None:
            stage, due = 0, when + timedelta(days=REVIEW_DAYS[0])
        elif when >= due:
            stage = min(stage + 1, len(REVIEW_DAYS) - 1)
            due = when + timedelta(days=REVIEW_DAYS[stage])
    return None if stage is None else {"due": due, "stage": stage}


def suggest_confidence(scored: float, possible: float) -> int | None:
    """Suggested 1-5 confidence from accuracy, only once at least 5 marks were attempted in the topic:
    under 40% -> 2, 40-59% -> 3, 60-79% -> 4, 80% and over -> 5 (never 1: that stays the student's own call)."""
    if possible < 5:
        return None
    p = 100.0 * scored / possible
    return 2 if p < 40 else 3 if p < 60 else 4 if p < 80 else 5


# ───────────────────────────── selecting questions ─────────────────────────────
class Ctx:
    """Everything a selection needs about one request's user."""

    def __init__(self, ix: Index, view: View, username: str):
        self.ix, self.view, self.username = ix, view, username
        self._att = self._flags = None

    @property
    def att(self):
        if self._att is None:
            self._att = attempts_of(self.username)
        return self._att

    @property
    def flags(self):
        if self._flags is None:
            self._flags = flags_of(self.username)
        return self._flags

    def mine(self) -> dict[str, str]:
        with db.ro() as con:
            return {r[0]: r[1] for r in con.execute("SELECT subject, level FROM user_subjects WHERE username=?", (self.username,))}


def level_ok(m: Meta, level: str) -> bool:
    return level == "HL" or m.level != "HL"


def fts_ids(q: str, limit: int = 3000) -> list[int] | None:
    toks = re.findall(r"\w+", q or "")[:8]
    if not toks:
        return None
    match = " ".join(f'"{t}"*' for t in toks)
    con = connect()
    try:
        return [r[0] for r in con.execute("SELECT rowid FROM qfts WHERE qfts MATCH ? ORDER BY rank LIMIT ?", (match, limit))]
    except sqlite3.Error:
        return []
    finally:
        con.close()


def select(ctx: Ctx, *, subject: str | None = None, level: str = "HL", paper: str | None = None, topics: list[str] | None = None, scope: str = "syllabus",
           q: str | None = None, command_term: str | None = None, marks_min: int | None = None, marks_max: int | None = None, year_min: int | None = None,
           year_max: int | None = None, sources: list[str] | None = None, status: str | None = None, mcq: bool | None = None, calc: bool | None = None,
           past_only: bool = False, skip_missing_images: bool = False, exact_level: bool = False, complete_only: bool = False) -> list[Meta]:
    ix, vis = ctx.ix, ctx.view.vis
    pool = ix.by_subject.get(subject, []) if subject else [m for ms in ix.by_subject.values() for m in ms]
    topic_set = set(topics) if topics else None
    smask = 0
    for s in sources or ():
        smask |= SRC_BIT[s]
    ct = command_term.lower() if command_term else None
    ids = None
    order = None
    if q:
        got = fts_ids(q) if ix.has_fts else []
        order = {qid: i for i, qid in enumerate(got or [])}
        ids = set(order)
    att = ctx.att if status in ("new", "wrong", "right") else None
    flags = ctx.flags if status == "flagged" else None
    out = []
    cur_cache: dict = {}
    for m in pool:
        mask = vis.get(m.id)
        if not mask:
            continue
        if ids is not None and m.id not in ids:
            continue
        if exact_level:
            if m.level != level and m.level != "SLHL":
                continue
        elif not level_ok(m, level):
            continue
        if paper is not None and m.paper != paper:
            continue
        if scope == "syllabus" or topic_set:
            cur = cur_cache.get(m.subject)
            if cur is None:
                cur = cur_cache[m.subject] = current_codes(ix, m.subject, level)
            mine_codes = [c for c in m.topics if c in cur]
            if not mine_codes:
                continue
            if topic_set and not topic_set.intersection(mine_codes):
                continue
        if smask and not (mask & smask):
            continue
        if past_only and not (mask & 1):
            continue
        if marks_min is not None and (m.marks or 0) < marks_min:
            continue
        if marks_max is not None and (m.marks or 0) > marks_max:
            continue
        if year_min is not None and (m.year is None or m.year < year_min):
            continue
        if year_max is not None and (m.year is None or m.year > year_max):
            continue
        if ct and ct not in m.cts:
            continue
        if mcq is not None and bool(m.mcq) != mcq:
            continue
        if calc is not None and m.calc != int(calc):
            continue
        if complete_only and m.inc:
            continue
        if skip_missing_images and m.miss:
            continue
        if att is not None:
            st = status_of(att.get(m.uid))
            if status == "new" and st is not None:
                continue
            if status == "wrong" and st not in ("wrong", "partial"):
                continue
            if status == "right" and st != "right":
                continue
        if flags is not None and m.uid not in flags:
            continue
        out.append(m)
    if order is not None:
        out.sort(key=lambda m: order.get(m.id, 10 ** 9))
    return out


def item(ctx: Ctx, m: Meta) -> dict:
    ix = ctx.ix
    names = topic_names(ix, m.subject)
    mask = ctx.view.vis.get(m.id, 0)
    att = ctx.att.get(m.uid)
    return {"id": m.id, "uid": m.uid, "ref": m.ref, "subject": m.subject, "subject_name": (subj(m.subject) or {}).get("name", m.subject), "incomplete": m.inc, "level": m.level, "paper": m.paper, "section": m.section, "marks": m.marks,
            "mcq": bool(m.mcq), "calculator": None if m.calc is None else bool(m.calc), "year": m.year, "session": m.session,
            "topics": [{"code": c, "name": names.get(c, c)} for c in m.topics if c in names], "source_label": short_source(m, mask),
            "source": source_of(m), "legacy": m.syllabus == "legacy", "images_missing": m.miss, "status": status_of(att), "flagged": m.uid in ctx.flags, "snippet": m.snip}


def sort_items(ms: list[Meta], how: str, seed: str | None, relevance: bool) -> list[Meta]:
    if how == "newest":
        return sorted(ms, key=lambda m: (-(m.year or 0), m.ref))
    if how == "oldest":
        return sorted(ms, key=lambda m: ((m.year or 9999), m.ref))
    if how == "marks":
        return sorted(ms, key=lambda m: (-(m.marks or 0), m.ref))
    if how == "random":
        r = random.Random(seed or "0")
        out = sorted(ms, key=lambda m: m.id)
        r.shuffle(out)
        return out
    if relevance:
        return ms  # full-text rank order from select()
    return sorted(ms, key=lambda m: (-(m.year or 0), m.ref))


# ───────────────────────────── practice sets ─────────────────────────────
def dedupe(ix: Index, ms: list[Meta], limit: int | None = None) -> list[Meta]:
    seen, banned, out = set(), set(), []
    for m in ms:
        if m.h in seen or m.id in banned:
            continue
        seen.add(m.h)
        banned |= ix.near.get(m.id, set())
        out.append(m)
        if limit and len(out) >= limit:
            break
    return out


def practice_minutes(ix: Index, level: str, ms: list[Meta]) -> int:
    return round(sum((m.marks or 0) * minutes_per_mark(ix, m.subject, level, m.paper) for m in ms))


# ───────────────────────────── the paper generator ─────────────────────────────
class CannotBuild(Exception):
    pass


def _fill(rng: random.Random, cands: list[Meta], target: int, n_hint: int, req: set | None, freq: dict, near: dict, tol: int = 2, attempts: int = 60,
          banned_h: set | None = None) -> list[Meta] | None:
    """Pick questions that add up to target (+-tol). Spread over topics (the requested ones, or all weighted by how often they occur in
    real papers); the size of each pick follows the marks still to place; finished with a swap search."""
    best, best_gap = None, 10 ** 9
    for _ in range(attempts):
        chosen, total, covered = [], 0, Counter()
        used_h, banned = set(banned_h or ()), set()
        pool = cands[:]
        rng.shuffle(pool)
        while target - total > 0:
            R = target - total
            slots = max(1, n_hint - len(chosen))
            want = R / slots
            ok = [m for m in pool if m.h not in used_h and m.id not in banned]
            feas = [m for m in ok if m.marks <= R] or [m for m in ok if m.marks <= R + tol]  # exact fit first; overshoot (within tol) only as a last resort
            if not feas:
                break
            ws = []
            for m in feas:
                ts = [t for t in m.topics if (req is None or t in req)]
                w = sum(freq.get(t, 1) / (1 + covered[t]) ** 2 for t in ts) if ts else 0.05
                ws.append(max(w, 1e-6) * math.exp(-abs(m.marks - want) / max(want, 1)))
            pick = rng.choices(feas, ws)[0]
            chosen.append(pick)
            total += pick.marks
            used_h.add(pick.h)
            banned |= near.get(pick.id, set())
            pool.remove(pick)
            for t in pick.topics:
                covered[t] += 1
        chosen, total = _swap(rng, chosen, pool, target, tol, used_h)
        gap = abs(total - target)
        if gap < best_gap:
            best, best_gap = chosen, gap
        if gap <= tol:
            return chosen
    return best if best_gap <= tol else None


def _swap(rng, chosen, pool, target, tol, used_h):
    total = sum(m.marks for m in chosen)
    if abs(total - target) <= tol:
        return chosen, total
    chosen = chosen[:]
    rest = [m for m in pool if m not in chosen and m.h not in used_h]
    gap = target - total
    # replace one pick by one other (or add one)
    for m in rng.sample(rest, len(rest)):
        if abs(gap - m.marks) <= tol:
            return chosen + [m], total + m.marks
    order = list(range(len(chosen)))
    rng.shuffle(order)
    for i in order:
        for m in rest:
            if abs(total - chosen[i].marks + m.marks - target) <= tol and (m.h == chosen[i].h or m.h not in used_h):
                chosen[i] = m
                return chosen, sum(x.marks for x in chosen)
    # replace two picks by one or one by two (bounded)
    have = Counter(m.marks for m in rest[:300])
    sums = {a + b for a in have for b in have if a != b or have[a] > 1}
    for i in order[:12]:
        if not any(abs(total - chosen[i].marks + x - target) <= tol for x in sums):
            continue  # no two marks add up to what is missing: do not try all 90,000 pairs
        for m in rest[:300]:
            for m2 in rest[:300]:
                if m is not m2 and m.h != m2.h and abs(total - chosen[i].marks + m.marks + m2.marks - target) <= tol:
                    chosen[i] = m
                    chosen.append(m2)
                    return chosen, sum(x.marks for x in chosen)
    return chosen, total


def generate(ctx: Ctx, key: str, level: str, paper: str, topics: list[str] | None, include_practice: bool, avoid_done: bool, total_marks: int | None,
             seed: int, number: int) -> dict:
    """Build one practice paper. Returns {spec, items, total_marks, minutes, title}."""
    ix = ctx.ix
    s = subj(key)
    info = paper_info(ix, key, level, paper)
    T = total_marks or info["total"]
    if not T:
        raise CannotBuild("The usual size of this paper is not known, so give a total mark.")
    if total_marks and info["total"] and total_marks > info["total"] * 1.5:
        raise CannotBuild(f"A {level} {paper_label(paper, info['mcq'])} has {info['total']} marks; choose at most {math.floor(info['total'] * 1.5)}.")
    rng = random.Random(seed)
    # only maths questions carry a calculator flag; there it must match the paper (AA paper 1 is non-calculator, AI paper 1 is calculator)
    base = dict(subject=key, level=level, paper=paper, topics=topics or None, scope="syllabus", past_only=not include_practice, mcq=info["mcq"],
                calc=info["calculator"] if (s or {}).get("family") == "math" else None, skip_missing_images=True, exact_level=True, complete_only=True)
    pool_all = [m for m in select(ctx, **base) if m.marks and m.marks > 0]
    if info["mcq"]:
        pool_all = [m for m in pool_all if m.marks == 1]
    if not pool_all:
        raise CannotBuild("There are no questions for that paper and those topics.")
    done = set(ctx.att) if avoid_done else set()
    reused = False
    freq: dict[str, int] = Counter()
    for m in pool_all:
        for t in m.topics:
            freq[t] += 1
    req = set(topics) if topics else None
    if req:
        names = topic_names(ix, key)
        req = req | {t for t in names if any(t.startswith(r + ".") for r in req)}
    n_hint = info["n"] or max(1, round(T / (_median([m.marks for m in pool_all]) or 1)))
    n_hint = max(1, round(n_hint * T / (info["total"] or T)))

    def attempt(pool):
        sections = None
        if not info["mcq"] and info["split_a"] and not total_marks_is_odd(T):
            A = [m for m in pool if m.section == "A"]
            B = [m for m in pool if m.section == "B"]
            if len(A) >= 3 and len(B) >= 2:
                ta = round(T * info["split_a"])
                pa = _fill(rng, A, ta, max(1, round(ta / (_median([m.marks for m in A]) or 1))), req, freq, ix.near)
                if pa is not None:
                    hs = {m.h for m in pa}
                    tb = T - sum(m.marks for m in pa)
                    pb = _fill(rng, B, tb, max(1, round(tb / (_median([m.marks for m in B]) or 1))), req, freq, ix.near, banned_h=hs)
                    if pb is not None:
                        sections = [("Section A", pa), ("Section B", pb)]
        if sections is None:
            chosen = _fill(rng, pool, T, n_hint, req, freq, ix.near)
            if chosen is None:
                return None
            sections = [(None, chosen)]
        return sections

    pool = [m for m in pool_all if m.uid not in done]
    res = attempt(pool) if pool else None
    if res is None and done:
        res = attempt(pool_all)
        reused = res is not None
    if res is None:
        have = sum(m.marks for m in pool_all)
        raise CannotBuild(f"Not enough questions for that: found {len(pool_all)} questions worth {have} marks, but a paper needs about {T}. Pick more topics, include practice questions or ask for fewer marks.")
    order = topic_order(ix, key)

    def keyf(m):
        return ((m.marks if not info["mcq"] else 0), min((order.get(t, 999) for t in m.topics), default=999), m.ref)

    sec_out, n = [], 0
    for name, ms in res:
        ms = sorted(ms, key=keyf)
        items = []
        for m in ms:
            n += 1
            items.append({"n": n, "uid": m.uid})
        sec_out.append({"name": name, "items": items})
    all_ms = [m for _, ms in res for m in ms]
    total = sum(m.marks for m in all_ms)
    mpm = info["mpm"] or 1.2
    minutes = round(total * mpm)
    short = (s or {}).get("short") or key
    title = f"{short} {level} · {paper_label(paper, info['mcq']).split(' (')[0]} · practice paper {number}"
    instr = instructions(key, level, paper, info, minutes, total, bool(sec_out[0]["name"]))
    spec = {"subject": key, "level": level, "paper": paper, "topics": topics or [], "include_practice": include_practice, "avoid_done": avoid_done,
            "total_marks": total_marks, "seed": seed, "target": T, "typical": {k: info[k] for k in ("total", "n", "split_a", "source", "mcq", "calculator")},
            "reused_done": reused, "instructions": instr, "calculator": info["calculator"], "mcq": info["mcq"], "paper_label": paper_label(paper, info["mcq"])}
    return {"title": title, "spec": spec, "items": {"sections": sec_out}, "total_marks": total, "minutes": minutes}


def total_marks_is_odd(T: int) -> bool:
    return T < 20  # too small to split into sections


def instructions(key: str, level: str, paper: str, info: dict, minutes: int, total: int, sectioned: bool) -> list[str]:
    out = [f"Time allowed: {minutes} minutes.", "Do not look at the markscheme until you have finished."]
    c = info["calculator"]
    if c is True:
        out.append("A graphic display calculator is required for some questions." if key.startswith("math") else "A calculator is allowed.")
    elif c is False:
        out.append("A calculator is not allowed.")
    if info["mcq"]:
        out.append("Answer all the questions. For each question choose the answer you consider to be the best.")
    elif sectioned:
        out.append("Section A: answer all questions. Section B: answer all questions.")
        out.append("Show your working: answers without working may not receive full marks.")
    else:
        out.append("Answer all the questions.")
    if key in DATA_BOOKLET:
        out.append(f"You need a clean copy of the {(subj(key) or {}).get('short', key)} {DATA_BOOKLET[key]}.")
    out.append(f"The maximum mark for this paper is {total}.")
    return out
