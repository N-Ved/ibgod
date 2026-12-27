"""HTTP API of the question bank (contract: /api/qb/*). Logic and data access are in qbank.py.

All routes need a signed-in user. When qbank.db does not exist every route except /status answers 503.
Student data (attempts, flags, saved papers) is keyed on the question `uid`, never on the build-specific id.
"""
from __future__ import annotations

import json
import mimetypes
import random
import re
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import auth, catalog, clock, config, db, qbank
from .auth import User, current_user

router = APIRouter(prefix="/api/qb")
KEY_RE = re.compile(r"^[a-z_]{2,40}$")
CODE_RE = re.compile(r"^[A-Za-z0-9.]{1,12}$")

PAPER_RE = re.compile(r"^\d[A-Za-z0-9]{0,6}$")
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml"}
SOURCES = tuple(qbank.SRC_BIT)


def _now() -> str:
    return qbank.now_iso()


# ───────────────────────────── plumbing ─────────────────────────────
def ctx_for(request: Request, user: User = Depends(current_user)) -> qbank.Ctx:
    try:
        ix = qbank.index()
    except qbank.NotBuilt:
        raise HTTPException(503, qbank.NOT_BUILT)
    view = qbank.view_for(ix, user.username, request.headers.get("cookie", ""))
    return qbank.Ctx(ix, view, user.username)


def check_key(ctx: qbank.Ctx, key: str | None) -> str | None:
    if key is None:
        return None
    if not KEY_RE.match(key) or not catalog.get_subject(key):
        raise HTTPException(404, "Unknown subject")
    return key


def my_level(ctx: qbank.Ctx, key: str | None, level: str | None) -> str:
    """The level to use: the one asked for, else the student's own in that subject, else HL."""
    if level is not None:
        if level not in ("HL", "SL"):
            raise HTTPException(422, "Level must be HL or SL")
        if key and level not in (catalog.get_subject(key)["levels"] or ["HL", "SL"]):
            raise HTTPException(422, f"{catalog.get_subject(key)['name']} has no {level} level")
        return level
    return ctx.mine().get(key, "HL") if key else "HL"


def check_topics(ix: qbank.Index, key: str | None, codes: list[str] | None) -> list[str] | None:
    """Topic or unit codes of this subject's catalogue; a unit code stands for all its topics."""
    if not codes:
        return None
    if not key:
        raise HTTPException(422, "Topics need a subject")
    if len(codes) > 80:
        raise HTTPException(422, "Too many topics")
    tl = qbank.topic_list(key)
    valid = {t["code"] for t in tl}
    out = []
    for c in codes:
        if not CODE_RE.match(c):
            raise HTTPException(422, "Invalid topic code")
        if c in valid:
            out.append(c)
        else:
            unit = [t["code"] for t in tl if t["unit"] == c]
            if not unit:
                raise HTTPException(422, f"Unknown topic {c}")
            out.extend(unit)
    return sorted(set(out))


def check_sources(src: list[str] | None) -> list[str] | None:
    if not src:
        return None
    if any(s not in SOURCES for s in src):
        raise HTTPException(422, "Unknown source")
    return list(dict.fromkeys(src))


def check_paper(key: str, level: str, paper: str | None) -> str | None:
    if paper is None:
        return None
    if not PAPER_RE.match(paper):
        raise HTTPException(422, "Invalid paper")
    if not qbank.paper_allowed(key, level, paper):
        raise HTTPException(422, f"Paper {paper} is not part of the {level} course")
    return paper


# ───────────────────────────── status, subjects, topics ─────────────────────────────
@router.get("/status")
def status(request: Request, user: User = Depends(current_user)):
    try:
        ix = qbank.index()
    except qbank.NotBuilt:
        return {"ready": False, "built_at": None, "counts": {"questions": 0, "subjects": 0}}
    view = qbank.view_for(ix, user.username, request.headers.get("cookie", ""))
    subjects = {ix.by_id[q].subject for q in view.vis}
    return {"ready": True, "built_at": ix.built_at, "counts": {"questions": len(view.vis), "subjects": len(subjects)}}


@router.get("/subjects")
def subjects(ctx: qbank.Ctx = Depends(ctx_for)):
    ix, vis = ctx.ix, ctx.view.vis
    with db.ro() as con:
        mine = [(r["subject"], r["level"]) for r in db.rows(con, "SELECT subject, level FROM user_subjects WHERE username=? ORDER BY position, id", (ctx.username,))]
    mine_level = dict(mine)
    out = {}
    for key, ms in ix.by_subject.items():
        if not catalog.get_subject(key):
            continue
        vm = [m for m in ms if m.id in vis]
        if not vm:
            continue
        s = catalog.get_subject(key)
        lvl = mine_level.get(key)
        eff = lvl or "HL"
        cur = qbank.current_codes(ix, key, eff)
        by_level = {"HL": 0, "SL": 0, "SLHL": 0}
        srcs = {name: 0 for name in qbank.SRC_BIT}
        cur_n = 0
        papers: dict[str, list[int]] = {}
        for m in vm:
            by_level[m.level] = by_level.get(m.level, 0) + 1
            for name, bit in qbank.SRC_BIT.items():
                if vis[m.id] & bit:
                    srcs[name] += 1
            if not qbank.level_ok(m, eff) or not qbank.paper_allowed(key, eff, m.paper):
                continue
            p = papers.setdefault(m.paper, [0, 0])
            p[1] += 1
            if any(c in cur for c in m.topics):
                cur_n += 1
                p[0] += 1
        plist = []
        for paper in sorted(papers, key=lambda p: (re.match(r"\d+", p).group(0) if re.match(r"\d+", p) else "9", p)):
            info = qbank.paper_info(ix, key, eff, paper)
            plist.append({"paper": paper, "label": qbank.paper_label(paper, info["mcq"]), "count": papers[paper][0], "count_all": papers[paper][1], "mcq": info["mcq"],
                          "calculator": info["calculator"], "typical_marks": info["total"],
                          "minutes": round(info["total"] * (info["mpm"] or 1.2)) if info["total"] else None})
        out[key] = {"key": key, "name": s["name"], "short": s.get("short"), "mine": key in mine_level, "level": lvl, "levels": s["levels"], "total": len(vm),
                    "current_topics": cur_n, "by_level": by_level, "papers": plist, "sources": srcs}
    order = {k: i for i, (k, _) in enumerate(mine)}
    items = sorted(out.values(), key=lambda s: (0, order[s["key"]], "") if s["key"] in order else (1, 0, s["name"].lower()))
    return {"subjects": items}


def _latest(att: dict) -> dict[str, tuple]:
    return {uid: a[-1] for uid, a in att.items() if a}


@router.get("/subjects/{key}/topics")
def subject_topics(key: str, level: str | None = None, ctx: qbank.Ctx = Depends(ctx_for)):
    check_key(ctx, key)
    lvl = my_level(ctx, key, level)
    ix, vis = ctx.ix, ctx.view.vis
    count, tried, scored, possible = {}, {}, {}, {}
    untagged = 0
    last = _latest(ctx.att)
    for m in ix.by_subject.get(key, []):
        if m.id not in vis or not qbank.level_ok(m, lvl):
            continue
        if not m.topics:
            untagged += 1
            continue
        a = last.get(m.uid)
        for c in m.topics:
            count[c] = count.get(c, 0) + 1
            if a:
                tried[c] = tried.get(c, 0) + 1
                scored[c] = scored.get(c, 0) + a[0]
                possible[c] = possible.get(c, 0) + a[1]
    units = []
    for u in catalog.get_subject(key)["units"]:
        ts = []
        for t in u["topics"]:
            if lvl == "SL" and t.get("hl_only"):
                continue
            c = t["code"]
            ts.append({"code": c, "name": t["name"], "hl_only": bool(t.get("hl_only")), "count": count.get(c, 0), "attempted": tried.get(c, 0),
                       "correct_pct": round(100 * scored[c] / possible[c]) if possible.get(c) else None})
        if ts:
            units.append({"code": u["code"], "name": u["name"], "topics": ts})
    return {"units": units, "untagged": untagged}


@router.get("/topic-counts")
def topic_counts(subject: str = Query(max_length=40), ctx: qbank.Ctx = Depends(ctx_for)):
    check_key(ctx, subject)
    lvl = my_level(ctx, subject, None)
    counts: dict[str, int] = {}
    cur = qbank.current_codes(ctx.ix, subject, lvl)
    for m in ctx.ix.by_subject.get(subject, []):
        if m.id in ctx.view.vis and qbank.level_ok(m, lvl):
            for c in m.topics:
                if c in cur:
                    counts[c] = counts.get(c, 0) + 1
    return {"counts": counts}


# ───────────────────────────── questions ─────────────────────────────
@router.get("/questions")
def list_questions(subject: str | None = Query(default=None, max_length=40), level: str | None = None, paper: str | None = Query(default=None, max_length=8),
                   topic: list[str] = Query(default=[]), q: str | None = Query(default=None, max_length=120),
                   command_term: str | None = Query(default=None, max_length=40), marks_min: int | None = Query(default=None, ge=0, le=500),
                   marks_max: int | None = Query(default=None, ge=0, le=500), year_min: int | None = Query(default=None, ge=1990, le=2100),
                   year_max: int | None = Query(default=None, ge=1990, le=2100), source: list[str] = Query(default=[]),
                   scope: Literal["syllabus", "all"] = "syllabus", status: Literal["new", "wrong", "right", "flagged"] | None = None,
                   complete: int = Query(default=0, ge=0, le=1), sort: Literal["relevance", "newest", "oldest", "marks", "random"] = "relevance", seed: str | None = Query(default=None, max_length=40),
                   offset: int = Query(default=0, ge=0, le=100000), limit: int = Query(default=20, ge=1, le=50), ctx: qbank.Ctx = Depends(ctx_for)):
    check_key(ctx, subject)
    lvl = my_level(ctx, subject, level)
    if paper is not None:
        if not PAPER_RE.match(paper):
            raise HTTPException(422, "Invalid paper")
    ms = qbank.select(ctx, subject=subject, level=lvl, paper=paper, topics=check_topics(ctx.ix, subject, topic), scope=scope, q=q, command_term=command_term,
                      marks_min=marks_min, marks_max=marks_max, year_min=year_min, year_max=year_max, sources=check_sources(source), status=status, complete_only=bool(complete))
    ms = qbank.sort_items(ms, sort, seed, bool(q))
    return {"total": len(ms), "items": [qbank.item(ctx, m) for m in ms[offset:offset + limit]]}


def _find(ctx: qbank.Ctx, ident: str) -> qbank.Meta:
    ix = ctx.ix
    if ident.isdigit():
        m = ix.by_id.get(int(ident))
    elif 3 <= len(ident) <= 200 and ident.isprintable():
        m = ix.by_uid.get(ident)
    else:
        m = None
    if not m or m.id not in ctx.view.vis:
        raise HTTPException(404, "Unknown question")
    return m


@router.get("/questions/{ident}")
def get_question(ident: str, ctx: qbank.Ctx = Depends(ctx_for)):
    m = _find(ctx, ident)
    con = qbank.connect()
    try:
        r = con.execute("SELECT q_html, ms_html, er_html, parts, command_terms FROM questions WHERE id=?", (m.id,)).fetchone()
    finally:
        con.close()
    if not r:
        raise HTTPException(404, "Unknown question")

    def js(x):
        try:
            return json.loads(x or "[]")
        except ValueError:
            return []
    out = qbank.item(ctx, m)
    labels, seen = [], set()
    for _, _, _, source, edition in qbank.visible_source_rows(ctx.ix, ctx.view, m.id):
        lab = qbank.source_label(source, edition)
        if lab not in seen:
            seen.add(lab)
            labels.append({"label": lab, "edition": edition if source == "ibqb" else None})
    atts = ctx.att.get(m.uid, [])
    out.update({"q_html": r["q_html"], "ms_html": r["ms_html"], "er_html": r["er_html"], "parts": js(r["parts"]), "command_terms": js(r["command_terms"]),
                "sources": labels, "attempts": [{"score": a[0], "max": a[1], "at": clock.show(a[2]), "mode": a[3]} for a in atts[-20:]]})
    return out


@router.get("/img/{image_id}")
def get_image(image_id: int, request: Request, ctx: qbank.Ctx = Depends(ctx_for)):
    qids = ctx.ix.img_q.get(image_id)
    if not qids or not any(q in ctx.view.vis for q in qids):
        raise HTTPException(404, "Not found")
    con = qbank.connect()
    try:
        r = con.execute("SELECT path, mime, data FROM images WHERE id=?", (image_id,)).fetchone()
    finally:
        con.close()
    if not r:
        raise HTTPException(404, "Not found")
    mime, data = r["mime"], r["data"]
    if data is None:
        root = config.LIBRARY_ROOT
        try:
            full = (root / r["path"]).resolve()
            # The page may be shared while the picture it points at is not: apply the library's own rules to the picture too.
            if not full.is_relative_to(root) or full.relative_to(root).parts[0] in config.EXCLUDE_TOP or r["path"] in qbank._hidden_paths() \
                    or not ctx.view.pol.visible(full.relative_to(root).as_posix()):
                raise HTTPException(404, "Not found")
            if not full.is_file() or full.stat().st_size > 20_000_000:
                raise HTTPException(404, "Not found")
            data = full.read_bytes()
        except OSError:
            raise HTTPException(404, "Not found")
        mime = mime or mimetypes.guess_type(full.name)[0]
    if mime not in IMAGE_TYPES:
        raise HTTPException(404, "Not found")
    etag = f'"{image_id}-{ctx.ix.sig[2]}"'
    headers = {"Cache-Control": "private, max-age=86400", "ETag": etag, "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(data, media_type=mime, headers=headers)


# ───────────────────────────── attempts, flags ─────────────────────────────
class AttemptIn(BaseModel):
    uid: str = Field(max_length=200)
    score: int = Field(ge=0, le=500)
    max: int = Field(ge=1, le=500)
    seconds: int | None = Field(default=None, ge=0, le=86400)
    mode: Literal["practice", "timed", "paper"] = "practice"
    paper_id: int | None = None


@router.post("/attempts")
def add_attempt(body: AttemptIn, ctx: qbank.Ctx = Depends(ctx_for)):
    m = _find(ctx, body.uid)
    if body.score > body.max:
        raise HTTPException(422, "Score is more than the marks")
    auth.rate_limit(ctx.username, "qb_attempt", 3000, 3600)
    with db.tx() as con:
        if body.paper_id is not None and not db.one(con, "SELECT 1 FROM qb_papers WHERE id=? AND username=?", (body.paper_id, ctx.username)):
            raise HTTPException(404, "Unknown paper")
        con.execute("INSERT INTO qb_attempts(username, uid, score, max, seconds, mode, paper_id, at) VALUES(?,?,?,?,?,?,?,?)",
                    (ctx.username, m.uid, body.score, body.max, body.seconds, body.mode, body.paper_id, _now()))
    st = qbank.review_state(qbank.attempts_of(ctx.username).get(m.uid, []))
    return {"ok": True, "review_due": clock.show(st["due"].isoformat(timespec="seconds")) if st else None}


class FlagIn(BaseModel):
    uid: str = Field(max_length=200)
    flagged: bool


@router.post("/flags")
def set_flag(body: FlagIn, ctx: qbank.Ctx = Depends(ctx_for)):
    m = _find(ctx, body.uid)
    with db.tx() as con:
        if body.flagged:
            n = con.execute("SELECT COUNT(*) FROM qb_flags WHERE username=?", (ctx.username,)).fetchone()[0]
            if n >= 2000:
                raise HTTPException(422, "Too many flagged questions")
            con.execute("INSERT OR IGNORE INTO qb_flags(username, uid) VALUES(?,?)", (ctx.username, m.uid))
        else:
            con.execute("DELETE FROM qb_flags WHERE username=? AND uid=?", (ctx.username, m.uid))
    return {"ok": True}


# ───────────────────────────── review, stats ─────────────────────────────
@router.get("/review")
def review(subject: str | None = Query(default=None, max_length=40), ctx: qbank.Ctx = Depends(ctx_for)):
    check_key(ctx, subject)
    cutoff = qbank.now()
    due, upcoming = [], 0
    for uid, att in ctx.att.items():
        m = ctx.ix.by_uid.get(uid)
        if not m or m.id not in ctx.view.vis or (subject and m.subject != subject):
            continue
        st = qbank.review_state(att)
        if not st:
            continue
        if st["due"] <= cutoff:
            due.append((st["due"], m))
        else:
            upcoming += 1
    due.sort(key=lambda x: (x[0], x[1].uid))
    out = []
    for when, m in due[:50]:
        it = qbank.item(ctx, m)
        it["due"] = clock.show(when.isoformat(timespec="seconds"))
        out.append(it)
    return {"due": out, "due_total": len(due), "upcoming": upcoming}


@router.get("/stats")
def stats(subject: str | None = Query(default=None, max_length=40), ctx: qbank.Ctx = Depends(ctx_for)):
    check_key(ctx, subject)
    ix = ctx.ix
    last = _latest(ctx.att)
    tried = sc = pos = 0
    per: dict[str, list[float]] = {}
    for uid, a in last.items():
        m = ix.by_uid.get(uid)
        if not m or (subject and m.subject != subject):
            continue
        tried += 1
        sc += a[0]
        pos += a[1]
        for c in m.topics:
            t = per.setdefault(c, [0, 0, 0])
            t[0] += 1
            t[1] += a[0]
            t[2] += a[1]
    by_topic = []
    if subject:
        with db.ro() as con:
            conf = {r[0]: r[1] for r in con.execute("SELECT topic_code, confidence FROM topic_state WHERE username=? AND subject=?", (ctx.username, subject))}
        lvl = my_level(ctx, subject, None)
        for t in qbank.topic_list(subject, lvl):
            n, s, p = per.get(t["code"], (0, 0, 0))
            by_topic.append({"code": t["code"], "name": t["name"], "attempted": n, "pct": round(100 * s / p) if p else None, "confidence": conf.get(t["code"]) or None,
                             "suggested_confidence": qbank.suggest_confidence(s, p)})
    recent = []
    allatt = [(a[2], a[4], uid, a) for uid, atts in ctx.att.items() for a in atts]
    for at, _id, uid, a in sorted(allatt, reverse=True)[:60]:
        m = ix.by_uid.get(uid)
        if not m or m.id not in ctx.view.vis or (subject and m.subject != subject):
            continue
        recent.append({"uid": uid, "ref": m.ref, "subject": m.subject, "paper": m.paper, "score": a[0], "max": a[1], "at": clock.show(at), "mode": a[3]})
        if len(recent) >= 10:
            break
    return {"attempted": tried, "marks_scored": sc, "marks_possible": pos, "by_topic": by_topic, "recent": recent}


# ───────────────────────────── practice sets ─────────────────────────────
class PracticeIn(BaseModel):
    subject: str = Field(max_length=40)
    level: Literal["HL", "SL"]
    paper: str | None = Field(default=None, max_length=8)
    topics: list[str] | None = None
    scope: Literal["syllabus", "all"] = "syllabus"
    source: str | list[str] | None = None
    status: Literal["new", "wrong", "right", "flagged"] | None = None
    count: int = Field(ge=1, le=40)
    timed: bool = False
    seed: int | None = Field(default=None, ge=0, le=2 ** 31)


@router.post("/practice")
def practice(body: PracticeIn, ctx: qbank.Ctx = Depends(ctx_for)):
    check_key(ctx, body.subject)
    lvl = my_level(ctx, body.subject, body.level)
    paper = check_paper(body.subject, lvl, body.paper)
    ms = qbank.select(ctx, subject=body.subject, level=lvl, paper=paper, topics=check_topics(ctx.ix, body.subject, body.topics), scope=body.scope,
                      sources=check_sources([body.source] if isinstance(body.source, str) else body.source), status=body.status, skip_missing_images=True, complete_only=True)
    ms = [m for m in ms if m.marks]
    if not ms:
        raise HTTPException(404, "No questions match that choice")
    rng = random.Random(body.seed if body.seed is not None else time.time_ns())
    rng.shuffle(ms)
    ms.sort(key=lambda m: 0 if qbank.status_of(ctx.att.get(m.uid)) is None else 1)  # questions not done yet first, each group stays shuffled
    pick = qbank.dedupe(ctx.ix, ms, body.count)
    rng.shuffle(pick)
    total = sum(m.marks for m in pick)
    return {"uids": [m.uid for m in pick], "ids": [m.id for m in pick], "total_marks": total,
            "minutes": qbank.practice_minutes(ctx.ix, lvl, pick) if body.timed else None}


# ───────────────────────────── practice papers ─────────────────────────────
class PaperIn(BaseModel):
    subject: str = Field(max_length=40)
    level: Literal["HL", "SL"]
    paper: str = Field(max_length=8)
    topics: list[str] | None = None
    include_practice: bool = False
    avoid_done: bool = True
    total_marks: int | None = Field(default=None, ge=1, le=300)
    seed: int | None = Field(default=None, ge=0, le=2 ** 31)


def _paper_row(con, ctx: qbank.Ctx, pid: int) -> dict:
    r = db.one(con, "SELECT * FROM qb_papers WHERE id=? AND username=?", (pid, ctx.username))
    if not r:
        raise HTTPException(404, "Unknown paper")
    return r


def _paper_object(ctx: qbank.Ctx, row: dict) -> dict:
    spec = json.loads(row["spec"])
    items = json.loads(row["items"])
    uids = [i["uid"] for s in items["sections"] for i in s["items"]]
    data = {}
    if uids:
        con = qbank.connect()
        try:
            for k in range(0, len(uids), 400):
                part = uids[k:k + 400]
                for r in con.execute(f"SELECT uid, id, ref, marks, q_html, ms_html, parts FROM questions WHERE uid IN ({','.join('?' * len(part))})", part):
                    data[r["uid"]] = r
        finally:
            con.close()
    sections, missing = [], 0
    for s in items["sections"]:
        qs = []
        for i in s["items"]:
            r = data.get(i["uid"])
            if r is None or r["id"] not in ctx.view.vis:
                missing += 1
                continue
            try:
                parts = json.loads(r["parts"] or "[]")
            except ValueError:
                parts = []
            qs.append({"number": i["n"], "id": r["id"], "uid": r["uid"], "ref": r["ref"], "source": qbank.source_of(ctx.ix.by_uid[r["uid"]]), "subject_name": (catalog.get_subject(ctx.ix.by_uid[r["uid"]].subject) or {}).get("name"), "marks": r["marks"], "q_html": r["q_html"], "ms_html": r["ms_html"], "parts": parts})
        sections.append({"name": s["name"], "questions": qs})
    sj = catalog.get_subject(spec["subject"]) or {}
    result = json.loads(row["result"]) if row["result"] else None
    if result:
        result["at"] = clock.show(result.get("at"))
    return {"id": row["id"], "title": row["title"], "subject": spec["subject"], "subject_name": sj.get("name", spec["subject"]), "level": spec["level"], "paper": spec["paper"],
            "paper_label": spec.get("paper_label"), "total_marks": row["total_marks"], "minutes": row["minutes"], "calculator": spec.get("calculator"), "mcq": spec.get("mcq"),
            "instructions": spec.get("instructions", []), "sections": sections, "missing": missing, "created": clock.show(row["created"]),
            "result": result}


@router.post("/papers")
def create_paper(body: PaperIn, ctx: qbank.Ctx = Depends(ctx_for)):
    check_key(ctx, body.subject)
    lvl = my_level(ctx, body.subject, body.level)
    paper = check_paper(body.subject, lvl, body.paper)
    topics = check_topics(ctx.ix, body.subject, body.topics)
    auth.rate_limit(ctx.username, "qb_paper", 60, 3600)
    seed = body.seed if body.seed is not None else random.SystemRandom().randrange(2 ** 31)
    with db.ro() as con:
        titles = [r[0] for r in con.execute("SELECT title FROM qb_papers WHERE username=?", (ctx.username,))]
    head = f"{catalog.get_subject(body.subject).get('short') or body.subject} {lvl} · {qbank.paper_label(paper, qbank.paper_info(ctx.ix, body.subject, lvl, paper)['mcq']).split(' (')[0]} · practice paper "
    number = 1 + max([int(t[len(head):]) for t in titles if t.startswith(head) and t[len(head):].isdigit()] or [0])
    try:
        made = qbank.generate(ctx, body.subject, lvl, paper, topics, body.include_practice, body.avoid_done, body.total_marks, seed, number)
    except qbank.CannotBuild as e:
        raise HTTPException(422, str(e))
    with db.tx() as con:
        cur = con.execute("INSERT INTO qb_papers(username, created, title, spec, items, total_marks, minutes) VALUES(?,?,?,?,?,?,?)",
                          (ctx.username, _now(), made["title"], json.dumps(made["spec"]), json.dumps(made["items"]), made["total_marks"], made["minutes"]))
        row = _paper_row(con, ctx, cur.lastrowid)
    return _paper_object(ctx, row)


@router.get("/papers")
def list_papers(ctx: qbank.Ctx = Depends(ctx_for)):
    out = []
    with db.ro() as con:
        for r in db.rows(con, "SELECT id, title, spec, total_marks, minutes, created, result FROM qb_papers WHERE username=? ORDER BY id DESC LIMIT 200", (ctx.username,)):
            spec = json.loads(r["spec"])
            res = json.loads(r["result"]) if r["result"] else None
            out.append({"id": r["id"], "title": r["title"], "subject": spec["subject"], "level": spec["level"], "paper": spec["paper"], "total_marks": r["total_marks"],
                        "minutes": r["minutes"], "created": clock.show(r["created"]), "status": "done" if res else "new",
                        "score": sum(res["scores"].values()) if res else None})
    return {"papers": out}


@router.get("/papers/{pid}")
def get_paper(pid: int, ctx: qbank.Ctx = Depends(ctx_for)):
    with db.ro() as con:
        row = _paper_row(con, ctx, pid)
    return _paper_object(ctx, row)


class ResultIn(BaseModel):
    scores: dict[str, int]
    seconds: int = Field(ge=0, le=86400)


@router.post("/papers/{pid}/result")
def paper_result(pid: int, body: ResultIn, ctx: qbank.Ctx = Depends(ctx_for)):
    with db.tx() as con:
        row = _paper_row(con, ctx, pid)
        items = json.loads(row["items"])
        marks = {}
        for s in items["sections"]:
            for i in s["items"]:
                m = ctx.ix.by_uid.get(i["uid"])
                marks[i["uid"]] = (m.marks if m else None) or 0
        if len(body.scores) > len(marks):
            raise HTTPException(422, "Too many scores")
        for uid, sc in body.scores.items():
            if uid not in marks:
                raise HTTPException(422, "A score is for a question that is not in this paper")
            if sc < 0 or sc > marks[uid]:
                raise HTTPException(422, "A score is outside the marks of its question")
        con.execute("UPDATE qb_papers SET result=? WHERE id=?", (json.dumps({"scores": body.scores, "seconds": body.seconds, "at": _now()}), pid))
    return {"ok": True}


@router.delete("/papers/{pid}")
def delete_paper(pid: int, ctx: qbank.Ctx = Depends(ctx_for)):
    with db.tx() as con:
        _paper_row(con, ctx, pid)
        con.execute("DELETE FROM qb_papers WHERE id=?", (pid,))
        con.execute("UPDATE qb_attempts SET paper_id=NULL WHERE username=? AND paper_id=?", (ctx.username, pid))
    return {"ok": True}
