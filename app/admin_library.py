"""Admin tools: library. Routes live under /api/admin (see app/admin.py).

Corrections to the classifier live in `resource_overrides` and are re-applied after every scan (indexer.apply_overrides).
A hidden file is dropped by `visible()` in access.bind, so no student query can return it. Everything here reads `resources`
directly (no visibility filter) so an admin can still find and un-hide it.
"""
from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import catalog, db, indexer
from .admin_common import admin_only, log_action
from .auth import User

router = APIRouter()

LEVELS = ("HL", "SL", "HLSL")
# Kinds the classifier can produce (the front end's labels); kinds already in the index are accepted too.
KINDS = ("textbook", "revision_guide", "workbook", "answers", "coursework_guide", "extra", "question_paper", "markscheme", "booklet", "audio", "topic_questions", "qb_home",
         "notes", "video", "page", "site_home", "subject_guide", "data_booklet", "grade_boundaries", "exam_schedule", "grade_descriptors", "text_types", "case_study",
         "ee_exemplar", "ia_exemplar", "tok_exemplar", "lit_guide", "literary_term", "worksheet", "admissions_test", "official_doc", "document", "calculator_rules",
         "exam_conduct", "teacher_support", "paper_samples")
_CLASSIFIED = "r.id, r.path, r.title, r.ext, r.collection, r.subject, r.level, r.kind, r.topic_code"


def _invalidate() -> None:
    """Student-facing caches in main.py hold resource lists and counts: drop them so a change shows at once."""
    from . import main  # late import: main imports this module
    main._catalog_cache.update(at=0.0, data=None)
    main._topic_cache.clear()


def _like(s: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", s) + "%"


def _known_subject(con, key: str) -> bool:
    if catalog.get_subject(key) and not key.startswith("custom:") or key in catalog.CORE_BY_KEY:
        return True
    return bool(con.execute("SELECT 1 FROM resources WHERE subject=? LIMIT 1", (key,)).fetchone())


def _subject_or_422(con, key: str) -> str:
    if not _known_subject(con, key):
        raise HTTPException(422, f"Unknown subject: {key}")
    return key


def _row(r: dict) -> dict:
    """A search hit: `override` holds only the fields the admin set (NULL = as classified), so an edit form can start from them."""
    ov = {k: r.pop("o_" + k) for k in indexer.OVERRIDABLE}
    return {**r, "overridden": bool(r["overridden"]), "hidden": bool(r["hidden"]), "override": ov if r["overridden"] else None}


# ───────────────────────── find files ─────────────────────────
@router.get("/library/search")
def search(q: str = Query(default="", max_length=200), subject: str | None = Query(default=None, max_length=80), kind: str | None = Query(default=None, max_length=40),
           hidden: bool | None = None, limit: int = Query(default=50, ge=1, le=200)):
    where, params = [], []
    for w in q.split()[:8]:
        where.append("(r.path LIKE ? ESCAPE '\\' OR r.title LIKE ? ESCAPE '\\')")
        params += [_like(w), _like(w)]
    if subject:
        where.append("r.subject IS NULL" if subject == "none" else "r.subject=?")
        params += [] if subject == "none" else [subject]
    if kind:
        where.append("r.kind=?")
        params.append(kind)
    if hidden is not None:
        where.append("COALESCE(o.hidden,0)=?")
        params.append(1 if hidden else 0)
    with db.ro() as con:
        rows = db.rows(con, f"""SELECT {_CLASSIFIED}, o.path IS NOT NULL AS overridden, COALESCE(o.hidden,0) AS hidden, o.note,
                                       o.subject AS o_subject, o.level AS o_level, o.topic_code AS o_topic_code, o.kind AS o_kind
                                FROM resources r LEFT JOIN resource_overrides o ON o.path=r.path
                                {'WHERE ' + ' AND '.join(where) if where else ''} ORDER BY r.title, r.path LIMIT ?""", (*params, limit))
    return {"results": [_row(r) for r in rows], "limit": limit}


@router.get("/library/subjects")
def subjects():
    with db.ro() as con:
        in_index = [r[0] for r in con.execute("SELECT DISTINCT subject FROM resources WHERE subject IS NOT NULL ORDER BY subject")]
        kinds = [r[0] for r in con.execute("SELECT DISTINCT kind FROM resources WHERE kind IS NOT NULL ORDER BY kind")]
    out = [{"key": s["key"], "name": s["name"], "levels": s["levels"],
            "topics": [{"code": t["code"], "name": t["name"], "unit": t["unit_name"]} for t in catalog.topics_for(s["key"], "HL")]} for s in catalog.catalogue_summary()]
    seen = {s["key"] for s in out}
    for key in [*catalog.CORE_BY_KEY, *in_index]:  # core components and tags the catalogue does not list (shared pools, other languages)
        if key not in seen and not key.startswith("custom:"):
            seen.add(key)
            c = catalog.CORE_BY_KEY.get(key) or catalog.get_subject(key) or {}
            out.append({"key": key, "name": c.get("name", key), "levels": c.get("levels", ["HL", "SL"]),
                        "topics": [{"code": t["code"], "name": t["name"], "unit": t["unit_name"]} for t in catalog.topics_for(key, "HL")] if catalog.get_subject(key) else []})
    return {"subjects": out, "levels": list(LEVELS), "kinds": sorted(set(KINDS) | set(kinds))}


# ───────────────────────── overrides ─────────────────────────
class OverrideIn(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    subject: str | None = Field(default=None, max_length=80)
    level: Literal["HL", "SL", "HLSL"] | None = None
    topic_code: str | None = Field(default=None, max_length=20)
    kind: str | None = Field(default=None, max_length=40)
    hidden: bool = False
    note: str | None = Field(default=None, max_length=300)


@router.put("/library/override")
def put_override(body: OverrideIn, user: User = Depends(admin_only)):
    subject, topic, kind = (body.subject or "").strip() or None, (body.topic_code or "").strip() or None, (body.kind or "").strip() or None
    note = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", body.note or "").strip() or None
    if not (subject or body.level or topic or kind or body.hidden):
        raise HTTPException(422, "Nothing to change: pick a subject, level, kind or topic, or hide the file")
    with db.tx() as con:
        res = db.one(con, "SELECT id, path FROM resources WHERE path=?", (body.path,))
        if not res:
            raise HTTPException(404, "File not found in the library index")
        if subject:
            _subject_or_422(con, subject)
        if kind and kind not in KINDS and not con.execute("SELECT 1 FROM resources WHERE kind=? LIMIT 1", (kind,)).fetchone():
            raise HTTPException(422, f"Unknown kind: {kind}")
        if topic:
            base = subject or (catalog.classify(body.path) or {}).get("subject")
            if not base:
                raise HTTPException(422, "Choose a subject before a topic")
            if topic not in {t["code"] for t in catalog.topics_for(base, "HL")}:
                raise HTTPException(422, f"Unknown topic {topic} for this subject")
        con.execute("""INSERT INTO resource_overrides(path, subject, level, topic_code, kind, hidden, note) VALUES(?,?,?,?,?,?,?)
                       ON CONFLICT(path) DO UPDATE SET subject=excluded.subject, level=excluded.level, topic_code=excluded.topic_code, kind=excluded.kind,
                       hidden=excluded.hidden, note=excluded.note""", (body.path, subject, body.level, topic, kind, 1 if body.hidden else 0, note))
        indexer.reclassify(con, body.path)  # fields dropped from an earlier override go back to the classifier's value, then the new ones apply
        indexer.apply_overrides(con, [body.path])
        log_action(con, user.username, "library.override", {"path": body.path, "subject": subject, "level": body.level, "topic_code": topic, "kind": kind, "hidden": body.hidden, "note": note})
    _invalidate()
    return {"ok": True}


@router.delete("/library/override")
def delete_override(path: str = Query(min_length=1, max_length=1000), user: User = Depends(admin_only)):
    with db.tx() as con:
        if not con.execute("DELETE FROM resource_overrides WHERE path=?", (path,)).rowcount:
            raise HTTPException(404, "No override for that file")
        indexer.reclassify(con, path)
        log_action(con, user.username, "library.override_removed", {"path": path})
    _invalidate()
    return {"ok": True}


@router.get("/library/overrides")
def overrides():
    with db.ro() as con:
        rows = db.rows(con, """SELECT o.path, o.subject AS o_subject, o.level AS o_level, o.topic_code AS o_topic_code, o.kind AS o_kind, o.hidden, o.note,
                                      r.id, r.title, r.ext, r.subject, r.level, r.kind, r.topic_code
                               FROM resource_overrides o LEFT JOIN resources r ON r.path=o.path ORDER BY COALESCE(r.title, o.path) LIMIT 1000""")
    out = []
    for r in rows:
        orig = None
        if r["id"]:
            try:
                m = catalog.classify(r["path"])
            except Exception:
                m = None
            orig = {k: m[k] for k in indexer.OVERRIDABLE} if m else None
        out.append({"path": r["path"], "id": r["id"], "missing": r["id"] is None, "title": r["title"], "ext": r["ext"], "hidden": bool(r["hidden"]), "note": r["note"],
                    "override": {k: r["o_" + k] for k in indexer.OVERRIDABLE}, "current": {k: r[k] for k in indexer.OVERRIDABLE} if r["id"] else None, "original": orig})
    return {"overrides": out}


# ───────────────────────── class textbooks ─────────────────────────
def _level_or_422(level: str) -> str:
    if level not in ("HL", "SL"):
        raise HTTPException(422, "Level must be HL or SL")
    return level


def _subject_key_or_422(key: str) -> str:
    if not (catalog.get_subject(key) and not key.startswith("custom:")):
        raise HTTPException(422, f"Unknown subject: {key}")
    return key


@router.get("/library/textbooks")
def textbooks(subject: str = Query(max_length=80), level: str = "HL"):
    """Candidates chosen the way main.textbooks does for a student (minus the per-user visibility), plus the current class book."""
    _subject_key_or_422(subject)
    _level_or_422(level)
    tags = catalog.subject_tags(subject)
    with db.ro() as con:
        rows = db.rows(con, f"""SELECT {_CLASSIFIED}, r.year, r.publisher FROM resources r WHERE r.subject IN ({','.join('?' * len(tags))}) AND r.collection='books' AND r.kind='textbook'
                                AND r.ext IN ('pdf','epub') AND (r.level IS NULL OR r.level IN (?, 'HLSL')) AND (r.lang IS NULL OR r.lang='en') AND COALESCE(r.syllabus,'current')='current'
                                AND r.path NOT IN (SELECT path FROM resource_overrides WHERE hidden=1) ORDER BY COALESCE(r.year,0) DESC, r.title LIMIT 60""", (*tags, level))
        cur = db.one(con, "SELECT r.id, r.path, r.title FROM class_books c JOIN resources r ON r.path=c.path WHERE c.subject=? AND c.level=?", (subject, level))
    return {"textbooks": [{**r, "class": bool(cur and cur["path"] == r["path"])} for r in rows], "current": cur}


@router.get("/library/class-books")
def class_books():
    with db.ro() as con:
        rows = db.rows(con, "SELECT c.subject, c.level, c.path, r.id, r.title FROM class_books c LEFT JOIN resources r ON r.path=c.path ORDER BY c.subject, c.level")
    return {"class_books": rows}


class ClassBookIn(BaseModel):
    subject: str = Field(max_length=80)
    level: Literal["HL", "SL"]
    path: str = Field(min_length=1, max_length=1000)


@router.put("/library/class-book")
def put_class_book(body: ClassBookIn, user: User = Depends(admin_only)):
    _subject_key_or_422(body.subject)
    with db.tx() as con:
        r = db.one(con, "SELECT r.path FROM resources r LEFT JOIN resource_overrides o ON o.path=r.path WHERE r.path=? AND r.collection='books' AND COALESCE(o.hidden,0)=0", (body.path,))
        if not r:
            raise HTTPException(422, "That file is not a (visible) book in the library")
        con.execute("INSERT INTO class_books(subject, level, path) VALUES(?,?,?) ON CONFLICT(subject, level) DO UPDATE SET path=excluded.path", (body.subject, body.level, body.path))
        log_action(con, user.username, "library.class_book", {"subject": body.subject, "level": body.level, "path": body.path})
    return {"ok": True}


@router.delete("/library/class-book")
def delete_class_book(subject: str = Query(max_length=80), level: str = Query(max_length=2), user: User = Depends(admin_only)):
    with db.tx() as con:
        if not con.execute("DELETE FROM class_books WHERE subject=? AND level=?", (subject, level)).rowcount:
            raise HTTPException(404, "No class textbook set for that subject and level")
        log_action(con, user.username, "library.class_book_removed", {"subject": subject, "level": level})
    return {"ok": True}
