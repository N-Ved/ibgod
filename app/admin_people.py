"""Admin tools: students. Routes live under /api/admin (see app/admin.py).

Only counts and plan data are shown here: never passwords, chats, uploaded works or feedback text.
"""
from __future__ import annotations

import json
import shutil
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import auth, catalog, clock, db, keydates, planfile, planner, works
from .admin_common import admin_only, log_action
from .auth import User

router = APIRouter()


def _subject_public(r: dict) -> dict:
    s = catalog.get_subject(r["subject"])
    return {"subject": r["subject"], "name": s["name"] if s else r["subject"], "short": s["short"] if s else r["subject"], "level": r["level"],
            "current_grade": r["current_grade"], "target_grade": r["target_grade"], "exam_date": r["exam_date"], "levels": s["levels"] if s else ["HL", "SL"]}


def _settings(u: dict) -> dict:
    try:
        return json.loads(u["settings"] or "{}")
    except ValueError:
        return {}


def _student(con, username: str) -> dict:
    u = db.one(con, "SELECT * FROM users WHERE username=?", (username.lower(),))
    if not u:
        raise HTTPException(404, "Student not found")
    return u


def _subject_row(con, username: str, key: str) -> dict:
    row = db.one(con, "SELECT * FROM user_subjects WHERE username=? AND subject=?", (username, key))
    if not row:
        raise HTTPException(404, "This student does not take that subject")
    return row


def _counts(con, table_sql: str) -> dict:
    return {r[0]: r[1] for r in con.execute(table_sql).fetchall()}


@router.get("/people")
def list_people(user: User = Depends(admin_only)):
    with db.ro() as con:
        users = db.rows(con, "SELECT username, display_name, onboarded, last_seen, settings FROM users ORDER BY COALESCE(last_seen, '') DESC, username")
        subs: dict[str, list] = {}
        for r in db.rows(con, "SELECT * FROM user_subjects ORDER BY username, position, id"):
            subs.setdefault(r["username"], []).append(_subject_public(r))
        todo = _counts(con, "SELECT username, COUNT(*) FROM tasks WHERE status='todo' GROUP BY username")
        done = _counts(con, "SELECT username, COUNT(*) FROM tasks WHERE status='done' GROUP BY username")
        dates = _counts(con, "SELECT username, COUNT(*) FROM events GROUP BY username")
        wk = _counts(con, "SELECT username, COUNT(*) FROM works GROUP BY username")
    return {"people": [{"username": u["username"], "display_name": u["display_name"], "onboarded": bool(u["onboarded"]), "last_seen": u["last_seen"], "subjects": subs.get(u["username"], []),
                        "todo": todo.get(u["username"], 0), "done": done.get(u["username"], 0), "key_dates": dates.get(u["username"], 0), "plan_mode": _settings(u).get("plan_mode") or "auto",
                        "works": wk.get(u["username"], 0)} for u in users], "me": user.username, "today": planner.today_local().isoformat()}


def _detail(con, username: str) -> dict:
    u = _student(con, username)
    st = _settings(u)
    today = planner.today_local()
    tasks = db.rows(con, "SELECT id, date, subject, kind, title, minutes, status, origin FROM tasks WHERE username=? AND date>=? AND date<=? ORDER BY date, sort, id",
                    (u["username"], today.isoformat(), (today + timedelta(days=13)).isoformat()))
    for t in tasks:
        t["subject_name"] = (catalog.get_subject(t["subject"]) or {}).get("short") if t["subject"] else None
    events = db.rows(con, "SELECT id, date, kind, subject, title, core_id, core_state FROM events WHERE username=? ORDER BY date, id", (u["username"],))
    meta = db.get_meta(con, f"plan:{u['username']}", {}) or {}
    n = lambda sql: con.execute(sql, (u["username"],)).fetchone()[0]  # noqa: E731
    return {"username": u["username"], "display_name": u["display_name"], "onboarded": bool(u["onboarded"]), "last_seen": u["last_seen"], "created_at": u["created_at"],
            "subjects": [_subject_public(r) for r in db.rows(con, "SELECT * FROM user_subjects WHERE username=? ORDER BY position, id", (u["username"],))],
            "settings": {k: st.get(k) for k in ("session_month", "session_year", "weekly_minutes", "exam_start", "content_deadline")},
            "plan_mode": st.get("plan_mode") or "auto", "plan": {k: meta.get(k) for k in ("title", "note", "loaded_at", "generated_at", "tasks")},
            "counts": {"todo": n("SELECT COUNT(*) FROM tasks WHERE username=? AND status='todo'"), "done": n("SELECT COUNT(*) FROM tasks WHERE username=? AND status='done'"),
                       "works": n("SELECT COUNT(*) FROM works WHERE username=?"), "key_dates": len(events)},
            "tasks": tasks, "events": [{"id": e["id"], "date": e["date"], "kind": e["kind"], "subject": e["subject"], "title": e["title"], "school": bool(e["core_id"]), "edited": e["core_state"] == "edited"} for e in events]}


@router.get("/people/{username}")
def person(username: str, user: User = Depends(admin_only)):
    with db.ro() as con:
        return _detail(con, username)


class SubjectPatch(BaseModel):
    level: Literal["HL", "SL"] | None = None
    current_grade: int | None = Field(default=None, ge=1, le=7)
    target_grade: int | None = Field(default=None, ge=1, le=7)


@router.patch("/people/{username}/subjects/{key}")
def patch_subject(username: str, key: str, body: SubjectPatch, user: User = Depends(admin_only)):
    with db.tx() as con:
        u = _student(con, username)["username"]
        row = _subject_row(con, u, key)
        subj = catalog.get_subject(key)
        level = body.level if subj and body.level in subj["levels"] else row["level"]
        cur = body.current_grade or row["current_grade"]
        target = max(body.target_grade or row["target_grade"], cur)
        con.execute("UPDATE user_subjects SET level=?, current_grade=?, target_grade=? WHERE id=?", (level, cur, target, row["id"]))
        if cur != row["current_grade"]:
            con.execute("INSERT INTO grade_log(username, subject, date, grade, note) VALUES(?,?,?,?,?)", (u, key, planner.today_local().isoformat(), cur, "admin"))
        if level != row["level"]:
            keydates.sync_user(con, u)
        log_action(con, user.username, "student_subject_edit", {"student": u, "subject": key, "level": [row["level"], level], "grade": [row["current_grade"], cur], "target": [row["target_grade"], target]})
        return {"person": _detail(con, u), "replan_suggested": (level, cur, target) != (row["level"], row["current_grade"], row["target_grade"])}


class SubjectAdd(BaseModel):
    subject: str = Field(max_length=80)
    level: Literal["HL", "SL"]
    current_grade: int = Field(default=4, ge=1, le=7)
    target_grade: int = Field(default=6, ge=1, le=7)


@router.post("/people/{username}/subjects")
def add_subject(username: str, body: SubjectAdd, user: User = Depends(admin_only)):
    subj = catalog.get_subject(body.subject)
    if not subj or body.subject.startswith("custom:"):
        raise HTTPException(404, "Unknown subject")
    with db.tx() as con:
        u = _student(con, username)["username"]
        n = con.execute("SELECT COUNT(*) FROM user_subjects WHERE username=?", (u,)).fetchone()[0]
        if con.execute("SELECT 1 FROM user_subjects WHERE username=? AND subject=?", (u, body.subject)).fetchone():
            raise HTTPException(409, "The student already takes this subject")
        if n >= 10:
            raise HTTPException(422, "A student can have at most 10 subjects")
        level = body.level if body.level in subj["levels"] else subj["levels"][0]
        con.execute("INSERT INTO user_subjects(username, subject, level, current_grade, target_grade, position) VALUES(?,?,?,?,?,?)",
                    (u, body.subject, level, body.current_grade, max(body.target_grade, body.current_grade), n))
        con.execute("INSERT INTO grade_log(username, subject, date, grade, note) VALUES(?,?,?,?,?)", (u, body.subject, planner.today_local().isoformat(), body.current_grade, "admin"))
        keydates.sync_user(con, u)
        log_action(con, user.username, "student_subject_add", {"student": u, "subject": body.subject, "level": level})
        return {"person": _detail(con, u), "replan_suggested": True}


@router.delete("/people/{username}/subjects/{key}")
def delete_subject(username: str, key: str, user: User = Depends(admin_only)):
    with db.tx() as con:
        u = _student(con, username)["username"]
        _subject_row(con, u, key)
        con.execute("DELETE FROM user_subjects WHERE username=? AND subject=?", (u, key))
        con.execute("DELETE FROM tasks WHERE username=? AND subject=? AND status='todo'", (u, key))
        con.execute("DELETE FROM topic_state WHERE username=? AND subject=?", (u, key))
        keydates.sync_user(con, u)
        log_action(con, user.username, "student_subject_remove", {"student": u, "subject": key})
        return {"person": _detail(con, u), "replan_suggested": True}


@router.post("/people/{username}/plan/load")
async def load_plan(username: str, request: Request, dry_run: bool = False, user: User = Depends(admin_only)):
    """Load a hand-made plan file for a student. With dry_run, only check it and report what would change."""
    raw = await request.body()
    if len(raw) > 3_000_000:
        raise HTTPException(413, "The plan file is too large (3 MB at most)")
    try:
        plan = json.loads(raw)
    except ValueError:
        raise HTTPException(422, "The file is not valid JSON")
    if not isinstance(plan, dict):
        raise HTTPException(422, "The file is not a plan file")
    with db.tx() as con:
        u = _student(con, username)["username"]
        try:
            if dry_run:
                res = planfile.check(con, u, plan)
                replaced = con.execute("SELECT COUNT(*) FROM tasks WHERE username=? AND status='todo' AND origin<>'manual'", (u,)).fetchone()[0]
                return {"ok": not res["errors"], "errors": res["errors"][:50], "error_count": len(res["errors"]), "warnings": res["warnings"][:50],
                        "warning_count": len(res["warnings"]), "summary": {**res["summary"], "replaces": replaced}}
            res = planfile.load(con, u, plan)
        except planfile.PlanError as e:
            raise HTTPException(422, "The plan file has problems: " + "; ".join(e.errors[:3]) + (f" (and {len(e.errors) - 3} more)" if len(e.errors) > 3 else ""))
        issues = planner.evaluate(con, u)
        log_action(con, user.username, "student_plan_load", {"student": u, "title": str(plan.get("title") or "")[:120], "tasks": res["tasks"]})
        return {"ok": True, "summary": res, "issues": issues["issues"], "person": _detail(con, u)}


@router.post("/people/{username}/plan/reset")
def reset_plan(username: str, user: User = Depends(admin_only)):
    """Back to automatic planning: rebuilds the plan from today (what the student's own switch does)."""
    with db.tx() as con:
        u = _student(con, username)["username"]
        planfile.set_mode(con, u, "auto")
        summary = planner.generate(con, u, keep_pinned=True)
        log_action(con, user.username, "student_plan_auto", {"student": u, "tasks": summary.get("tasks")})
        return {"summary": summary, "person": _detail(con, u)}


@router.post("/people/{username}/replan")
def replan(username: str, user: User = Depends(admin_only)):
    """The student's Re-plan button: rebuild an automatic plan, or only move missed sessions forward in a hand-made one."""
    with db.tx() as con:
        u = _student(con, username)["username"]
        summary = planner.generate(con, u, keep_pinned=True)
        log_action(con, user.username, "student_replan", {"student": u, "tasks": summary.get("tasks")})
        return {"summary": summary, "person": _detail(con, u)}


class DeleteIn(BaseModel):
    confirm: str = Field(max_length=80)


@router.delete("/people/{username}")
def delete_person(username: str, body: DeleteIn, user: User = Depends(admin_only)):
    username = username.lower()
    if username == user.username:
        raise HTTPException(422, "You cannot delete your own account here")
    with db.tx() as con:
        u = _student(con, username)["username"]
        if body.confirm != u:
            raise HTTPException(422, "Type the username to confirm")
        counts = {"tasks": con.execute("SELECT COUNT(*) FROM tasks WHERE username=?", (u,)).fetchone()[0], "works": con.execute("SELECT COUNT(*) FROM works WHERE username=?", (u,)).fetchone()[0]}
        con.execute("DELETE FROM users WHERE username=?", (u,))
        con.execute("DELETE FROM usage_log WHERE username=?", (u,))
        clock.forget(con, u)
        con.execute("DELETE FROM meta WHERE key=?", (f"plan:{u}",))
        log_action(con, user.username, "student_delete", {"student": u, **counts})
    shutil.rmtree(works.user_dir(u), ignore_errors=True)  # uploaded works
    auth.forget(u)
    return {"ok": True}
