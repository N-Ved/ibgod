"""Admin tools: the school key dates shared by every account. Routes live under /api/admin (see app/admin.py).

Built-in dates come from app/key_dates*.py; what an admin changes is kept in `key_date_edits` and applied on top by
keydates.load_core, so it survives a restart. After every change the shared table is rebuilt and every account is synced at once.
"""
from __future__ import annotations

import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import catalog, db, keydates, planner
from .admin_common import admin_only, log_action
from .auth import User

router = APIRouter()
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FIELDS = ("date", "kind", "subjects", "levels", "title", "note", "prep", "topics")


class DateIn(BaseModel):
    date: str
    kind: Literal["test", "deadline", "exam"] = "test"
    title: str = Field(min_length=1, max_length=160)
    note: str | None = Field(default=None, max_length=300)
    prep: int | None = Field(default=None, ge=0, le=1200)
    subjects: list[str] | None = Field(default=None, max_length=60)  # catalogue keys; null = every student
    levels: list[Literal["HL", "SL"]] | None = None  # null = both
    topics: dict[str, list[str]] | None = None  # {subject key: [topic codes]}


class DatePatch(BaseModel):
    date: str | None = None
    kind: Literal["test", "deadline", "exam"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    note: str | None = Field(default=None, max_length=300)
    prep: int | None = Field(default=None, ge=0, le=1200)
    subjects: list[str] | None = Field(default=None, max_length=60)
    levels: list[Literal["HL", "SL"]] | None = None
    topics: dict[str, list[str]] | None = None


def _text(s: str | None, n: int) -> str | None:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s).strip()[:n] or None if s is not None else None


def _builtin() -> dict[str, dict]:
    """The dates in the data files, in the same shape the API uses."""
    out = {}
    for k in keydates.KEY_DATES + keydates.EXAM_DATES:
        prep = k.get("prep")
        out[k["id"]] = {"date": k["date"], "kind": k["kind"], "subjects": k.get("subjects"), "levels": k.get("levels"), "title": k["title"], "note": k.get("note"),
                        "prep": keydates.DEFAULT_PREP.get(k["kind"], 0) if prep is None else prep, "topics": keydates.TEST_TOPICS.get(k["id"]) or None, "src": k.get("src")}
    return out


def _from_row(r: dict) -> dict:
    return {"date": r["date"], "kind": r["kind"], "subjects": json.loads(r["subjects"]) if r["subjects"] else None, "levels": json.loads(r["levels"]) if r["levels"] else None,
            "title": r["title"], "note": r["note"], "prep": r["prep_minutes"], "topics": json.loads(r["topics"]) if r["topics"] else None, "src": r["src"]}


def _clean(f: dict) -> dict:
    """Check a whole date and return it in its stored form. Same date rules as main.check_date."""
    d = f["date"]
    if not ISO_DATE.match(d or "") or planner.parse_date(d) is None:
        raise HTTPException(422, "Invalid date")
    title = _text(f["title"], 160)
    if not title:
        raise HTTPException(422, "A title is required")
    subjects = f.get("subjects")
    if subjects is not None:
        subjects = list(dict.fromkeys(subjects))
        if not subjects:
            raise HTTPException(422, "Pick at least one subject, or choose everyone")
        for k in subjects:
            if k.startswith("custom:") or not catalog.get_subject(k):
                raise HTTPException(422, f"Unknown subject: {k}")
    levels = sorted(set(f.get("levels") or [])) or None
    if levels == ["HL", "SL"] or subjects is None:
        levels = None
    topics = {}
    for k, codes in (f.get("topics") or {}).items():
        if subjects is None or k not in subjects:
            raise HTTPException(422, f"Topics given for a subject that is not selected: {k}")
        known = {t["code"] for t in catalog.topics_for(k, "HL")}
        bad = [c for c in codes if c not in known]
        if bad:
            raise HTTPException(422, f"Unknown topic code for {k}: {bad[0]}")
        if codes:
            topics[k] = list(dict.fromkeys(codes))
    prep = keydates.DEFAULT_PREP[f["kind"]] if f.get("prep") is None else f["prep"]
    return {"date": d, "kind": f["kind"], "subjects": subjects, "levels": levels, "title": title, "note": _text(f.get("note"), 300), "prep": prep, "topics": topics or None}


def _merge(base: dict, changes: dict) -> dict:
    new = {**base, **changes}
    if "topics" not in changes and new.get("topics"):  # changing the subjects drops topics of subjects no longer listed
        new["topics"] = {k: v for k, v in new["topics"].items() if new.get("subjects") and k in new["subjects"]}
    return new


def _edits(con) -> dict[str, dict]:
    return {e["id"]: e for e in db.rows(con, "SELECT * FROM key_date_edits")}


def _listing(con) -> list[dict]:
    core = _builtin()
    edits = _edits(con)
    held = {r["core_id"]: (r["n"], r["following"]) for r in db.rows(con, "SELECT core_id, COUNT(DISTINCT username) n, COUNT(DISTINCT CASE WHEN core_state='synced' THEN username END) following FROM events WHERE core_id IS NOT NULL GROUP BY core_id")}
    out = []
    for r in db.rows(con, "SELECT * FROM key_dates"):
        e = edits.get(r["id"])
        edited = bool(e and not e["custom"] and not e["deleted"])
        out.append({"id": r["id"], **_from_row(r), "custom": r["id"] in edits and bool(edits[r["id"]]["custom"]), "edited": edited, "deleted": False,
                    "original": {k: core[r["id"]][k] for k in FIELDS} if edited else None})
    for i, e in edits.items():
        if e["deleted"] and not e["custom"] and i in core:
            out.append({"id": i, **core[i], "custom": False, "edited": False, "deleted": True, "original": None})
    for d in out:
        d["students"], d["following"] = held.get(d["id"], (0, 0))
        d["following"] = d["following"] or 0
    out.sort(key=lambda d: (d["date"], d["id"]))
    return out


def _subjects() -> list[dict]:
    return [{"key": s["key"], "name": s["name"], "short": s["short"], "levels": s["levels"], "group_name": s["group_name"],
             "topics": [{"code": t["code"], "name": t["name"], "unit": t["unit_name"]} for t in catalog.topics_for(s["key"], "HL")]} for s in catalog.catalogue_summary()]


def _done(con, user: User, action: str, id: str, detail: dict) -> dict:
    updated = keydates.resync_all(con)
    log_action(con, user.username, action, {"id": id, **detail, "students_updated": updated})
    return {"id": id, "updated": updated, "dates": _listing(con)}


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:30].strip("-") or "date"


@router.get("/dates")
def list_dates(user: User = Depends(admin_only)):
    with db.ro() as con:
        dates = _listing(con)
    return {"dates": dates, "subjects": _subjects(), "today": planner.today_local().isoformat()}


@router.post("/dates")
def add_date(body: DateIn, user: User = Depends(admin_only)):
    f = _clean(body.model_dump())
    with db.tx() as con:
        base = f"a-{f['date']}-{_slug(f['title'])}"
        n = 1
        while con.execute("SELECT 1 FROM key_date_edits WHERE id=?", (f"{base}-{n}",)).fetchone():
            n += 1
        id = f"{base}-{n}"
        con.execute("INSERT INTO key_date_edits(id, custom, deleted, fields) VALUES(?,1,0,?)", (id, json.dumps({**f, "src": "admin"})))
        return _done(con, user, "date_add", id, {"date": f["date"], "title": f["title"]})


@router.patch("/dates/{id}")
def change_date(id: str, body: DatePatch, user: User = Depends(admin_only)):
    changes = body.model_dump(exclude_unset=True)
    if any(changes.get(k) is None for k in ("date", "kind", "title") if k in changes):
        raise HTTPException(422, "Date, type and title cannot be empty")
    if "prep" in changes and changes["prep"] is None:
        del changes["prep"]
    with db.tx() as con:
        e = db.one(con, "SELECT * FROM key_date_edits WHERE id=?", (id,))
        core = _builtin().get(id)
        if e and e["custom"]:
            new = _clean(_merge({k: v for k, v in json.loads(e["fields"]).items() if k != "src"}, changes))
            con.execute("UPDATE key_date_edits SET fields=? WHERE id=?", (json.dumps({**new, "src": "admin"}), id))
        elif core:
            if e and e["deleted"]:
                raise HTTPException(409, "This date is deleted. Reset it to bring it back first")
            orig = _clean({k: core[k] for k in FIELDS})
            new = _clean(_merge({**orig, **json.loads(e["fields"] if e else "{}")}, changes))
            diff = {k: new[k] for k in FIELDS if new[k] != orig[k]}
            if diff:
                con.execute("INSERT INTO key_date_edits(id, custom, deleted, fields) VALUES(?,0,0,?) ON CONFLICT(id) DO UPDATE SET fields=excluded.fields", (id, json.dumps(diff)))
            else:
                con.execute("DELETE FROM key_date_edits WHERE id=?", (id,))
        else:
            raise HTTPException(404, "Date not found")
        return _done(con, user, "date_edit", id, {"fields": sorted(changes)})


@router.delete("/dates/{id}")
def delete_date(id: str, user: User = Depends(admin_only)):
    with db.tx() as con:
        e = db.one(con, "SELECT * FROM key_date_edits WHERE id=?", (id,))
        if e and e["custom"]:
            con.execute("DELETE FROM key_date_edits WHERE id=?", (id,))
            con.execute("DELETE FROM core_dismissed WHERE core_id=?", (id,))
        elif id in _builtin():
            con.execute("INSERT INTO key_date_edits(id, custom, deleted, fields) VALUES(?,0,1,'{}') ON CONFLICT(id) DO UPDATE SET deleted=1, fields='{}'", (id,))
        else:
            raise HTTPException(404, "Date not found")
        return _done(con, user, "date_delete", id, {"custom": bool(e and e["custom"])})


@router.post("/dates/{id}/reset")
def reset_date(id: str, user: User = Depends(admin_only)):
    with db.tx() as con:
        e = db.one(con, "SELECT * FROM key_date_edits WHERE id=?", (id,))
        if id not in _builtin():
            raise HTTPException(404 if not e else 422, "Date not found" if not e else "A date added here has no built-in version. Delete it instead")
        con.execute("DELETE FROM key_date_edits WHERE id=?", (id,))
        return _done(con, user, "date_reset", id, {})
