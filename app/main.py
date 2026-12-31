"""IB God HTTP API."""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import access, admin, advice, apps, auth, backup, catalog, clock, config, db, indexer, keydates, planfile, planner, qbank_api, search, works
from .auth import User, current_user
from .knowledge import FAMILY_TIPS, GRADE_BANDS, TECHNIQUES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("ibgod")

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; media-src 'self'; "
       "manifest-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
SUBJECT_KEY = re.compile(r"^(?:[a-z_]{2,40}|(?:lang_a_ll|lang_a_lit|lang_b|ab_initio):[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)?|custom:[A-Za-z0-9][A-Za-z0-9 &'()+.,-]{0,58})$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INLINE_TYPES = {"pdf": "application/pdf", "mp4": "video/mp4", "webm": "video/webm", "mov": "video/quicktime", "mp3": "audio/mpeg", "m4a": "audio/mp4",
                "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "txt": "text/plain; charset=utf-8"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    os.umask(0o077)  # database, WAL and temp files are readable by this service account only
    if config.DEV_USER:
        if auth._resolve_proxies(force=True):
            raise RuntimeError("IBGOD_DEV_USER must never be set on a network where the reverse proxy is reachable")
        log.warning("DEVELOPMENT MODE: every request is treated as user %r. Never use this behind the public proxy.", config.DEV_USER)
    db.init()
    for path in (config.DATA_DIR, config.DB_PATH):
        try:
            os.chmod(path, 0o700 if path.is_dir() else 0o600)
        except OSError:
            pass
    with db.tx() as con:
        log.info("School key dates: %s", keydates.startup(con))
    if config.AUTO_INDEX:
        indexer.start()
    if config.BACKGROUND_JOBS:
        backup.start()
    yield
    indexer.stop()


app = FastAPI(title="IB God", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(admin.router)
app.include_router(qbank_api.router)


@app.middleware("http")
async def security(request: Request, call_next):
    path = request.url.path
    clock.use(request.cookies.get(clock.COOKIE))
    if path.startswith("/api/"):
        try:
            auth.csrf_guard(request)
        except HTTPException as e:
            return JSONResponse({"detail": e.detail}, status_code=e.status_code)
    response: Response = await call_next(request)
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "same-origin")
    if not path.startswith(("/api/", "/healthz")) and "cache-control" not in h:
        h["Cache-Control"] = "no-cache, max-age=0, must-revalidate"
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    h.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
    if not path.startswith("/api/files/"):
        h.setdefault("Content-Security-Policy", CSP)
        h.setdefault("X-Frame-Options", "DENY")
    if path.startswith("/api/") and "cache-control" not in h:
        h["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"detail": "Something went wrong on the server."}, status_code=500)


@contextmanager
def ro_for(user: User):
    """Read connection where `visible(r.path)` applies this user's FileBrowser access."""
    with db.ro() as con:
        access.bind(con, user.username)
        yield con


@contextmanager
def tx_for(user: User):
    with db.tx() as con:
        access.bind(con, user.username)
        yield con


def now_iso() -> str:
    return clock.now().isoformat(timespec="seconds")


def check_key(key: str) -> str:
    if not SUBJECT_KEY.match(key) or not catalog.get_subject(key):
        raise HTTPException(404, "Unknown subject")
    return key


def check_date(s: str) -> str:
    if not ISO_DATE.match(s or "") or planner.parse_date(s) is None:
        raise HTTPException(422, "Invalid date")
    return s


def my_subject(con, username: str, key: str) -> dict:
    row = db.one(con, "SELECT * FROM user_subjects WHERE username=? AND subject=?", (username, key))
    if not row:
        raise HTTPException(404, "You do not take this subject")
    return row


def subject_label(key: str | None) -> str:
    s = catalog.get_subject(key) if key else None
    return s["short"] if s else ""


def task_public(t: dict) -> dict:
    meta = json.loads(t.get("meta") or "{}")
    return {"id": t["id"], "subject": t["subject"], "subject_name": subject_label(t["subject"]), "kind": t["kind"], "title": t["title"], "detail": t["detail"],
            "topic_code": t["topic_code"], "date": t["date"], "minutes": t["minutes"], "status": t["status"], "pinned": bool(t["pinned"]), "origin": t["origin"],
            "resources": meta.get("resources") or [], "markschemes": meta.get("markschemes") or [], "legacy": bool(meta.get("legacy")), "n": meta.get("n")}


# ───────────────────────── session / profile ─────────────────────────
_catalog_cache: dict[str, tuple] = {}  # username -> (time, access policy, data); the counts only include files that person may see


def catalogue(user: User) -> list[dict]:
    pol, hit = access.policy(user.username), _catalog_cache.get(user.username)
    if hit and hit[1] == pol and time.time() - hit[0] < 600:
        return hit[2]
    items = {s["key"]: {**s, "resources": 0} for s in catalog.catalogue_summary()}
    with ro_for(user) as con:
        for r in db.rows(con, "SELECT subject, COUNT(*) n FROM resources r WHERE subject IS NOT NULL AND visible(r.path) GROUP BY subject"):
            key = r["subject"]
            if key in items:
                items[key]["resources"] = r["n"]
            elif ":" in key and not key.startswith(("shared:", "custom:")) and r["n"] >= 6:
                s = catalog.get_subject(key)
                if s:
                    items[key] = {"key": s["key"], "name": s["name"], "short": s["short"], "group": s["group"], "group_name": catalog.GROUP_NAMES.get(s["group"], "Other"),
                                  "levels": s["levels"], "family": s.get("family"), "language": s.get("language"), "resources": r["n"]}
    data = sorted(items.values(), key=lambda s: (s["group"], s["name"]))
    if any(s["resources"] for s in data):
        _catalog_cache[user.username] = (time.time(), pol, data)
    return data


def me_payload(user: User) -> dict:
    with ro_for(user) as con:
        row = db.one(con, "SELECT * FROM users WHERE username=?", (user.username,)) or {}
        subs = db.rows(con, "SELECT * FROM user_subjects WHERE username=? ORDER BY position, id", (user.username,))
        # the chosen textbook of each subject, for the shortcut on the subject tiles (only if this user may open it)
        ids = [s["textbook_id"] for s in subs if s.get("textbook_id")]
        books = {b["id"]: b for b in db.rows(con, f"SELECT id, title FROM resources r WHERE r.id IN ({','.join('?' * len(ids))}) AND visible(r.path)", ids)} if ids else {}
    settings = json.loads(row.get("settings") or "{}")
    for s in subs:
        c = catalog.get_subject(s["subject"]) or {}
        s.update(name=c.get("name", s["subject"]), short=c.get("short", s["subject"]), group=c.get("group", 0), family=c.get("family"))
        b = books.get(s.get("textbook_id"))
        s["textbook"] = {"id": b["id"], "title": b["title"], "url": f"/api/files/{b['id']}/open"} if b else None
    idx = indexer.status()
    return {"build": BUILD, "username": user.username, "display_name": row.get("display_name") or user.name, "email": row.get("email") or user.email, "is_admin": user.is_admin,
            "onboarded": bool(row.get("onboarded")), "settings": settings, "subjects": subs, "today": planner.today_local().isoformat(),
            "index": {"phase": idx["phase"], "text_done": 100 * idx["text_done"] // max(1, idx["text_total"]), "text_total": 100 if idx["text_total"] else 0},
            "links": {"logout": config.LOGOUT_URL, "docs": config.DOCS_BASE, "view": config.VIEW_BASE}}


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/me")
def get_me(user: User = Depends(current_user)):
    return me_payload(user)


def _build_id() -> str:
    """Changes whenever any file of the web app changes, so open tabs can tell they are out of date."""
    import hashlib
    h = hashlib.sha1()
    for f in sorted(config.WEB_DIR.rglob("*")):
        if f.is_file():
            st = f.stat()
            h.update(f"{f.relative_to(config.WEB_DIR)}:{st.st_size}:{int(st.st_mtime)}".encode())
    return h.hexdigest()[:12]


BUILD = _build_id()


@app.get("/api/ping")
def ping(user: User = Depends(current_user)):
    return {"ok": True, "today": planner.today_local().isoformat(), "build": BUILD}


@app.get("/api/catalog")
def get_catalog(user: User = Depends(current_user)):
    return {"subjects": catalogue(user), "groups": catalog.GROUP_NAMES}


@app.get("/api/catalog/units")
def catalog_units(subject: str, level: str = "HL", user: User = Depends(current_user)):
    """Units of a subject at a level (for the setup step that asks what has been taught already)."""
    check_key(subject)
    lv = level if level in ("HL", "SL") else "HL"
    units: dict[str, dict] = {}
    for t in catalog.topics_for(subject, lv):
        if t.get("optional") and not t.get("default_on"):
            continue
        u = units.setdefault(t["unit_code"], {"code": t["unit_code"], "name": t["unit_name"], "topics": 0})
        u["topics"] += 1
    return {"units": list(units.values())}


@app.get("/api/textbooks")
def textbooks(subject: str, level: str = "HL", user: User = Depends(current_user)):
    check_key(subject)
    tags = catalog.subject_tags(subject)
    with ro_for(user) as con:
        rows = db.rows(con, f"""SELECT {search.RES_COLS} FROM resources r WHERE r.subject IN ({','.join('?' * len(tags))}) AND r.collection='books' AND r.kind='textbook'
                                AND r.ext IN ('pdf','epub') AND (r.level IS NULL OR r.level IN (?, 'HLSL')) AND (r.lang IS NULL OR r.lang='en') AND COALESCE(r.syllabus,'current')='current' AND visible(r.path)
                                ORDER BY COALESCE(r.year,0) DESC, r.title LIMIT 60""", (*tags, level if level in ("HL", "SL") else "HL"))
        # The class textbook (set by an admin) comes first, even when it would not have made the list above.
        cb = db.one(con, f"SELECT {search.RES_COLS} FROM class_books c JOIN resources r ON r.path=c.path WHERE c.subject=? AND c.level=? AND visible(r.path)", (subject, level if level in ("HL", "SL") else "HL"))
    out = [search.public(r) for r in rows]
    if cb:
        out = [{**search.public(cb), "class": True}] + [b for b in out if b["id"] != cb["id"]]
    return {"textbooks": out}


class SubjectIn(BaseModel):
    subject: str = Field(max_length=80)
    level: Literal["HL", "SL"]
    current_grade: int = Field(ge=1, le=7)
    target_grade: int = Field(ge=1, le=7)
    textbook_id: int | None = None
    textbook_other: str | None = Field(default=None, max_length=160)
    exam_date: str | None = None
    covered_units: list[str] | None = Field(default=None, max_length=40)  # units already taught in class -> "Introduced"

    @field_validator("exam_date")
    @classmethod
    def _d(cls, v):
        if v in (None, ""):
            return None
        if not ISO_DATE.match(v) or planner.parse_date(v) is None:
            raise ValueError("invalid date")
        return v


class SetupIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    session_month: Literal["May", "November"]
    session_year: int = Field(ge=2024, le=2040)
    subjects: list[SubjectIn] = Field(min_length=1, max_length=10)
    weekly_minutes: list[int] = Field(min_length=7, max_length=7)
    exam_start: str | None = None

    @field_validator("weekly_minutes")
    @classmethod
    def _w(cls, v):
        if any(x < 0 or x > 720 for x in v):
            raise ValueError("minutes per day must be between 0 and 720")
        return v

    @field_validator("exam_start")
    @classmethod
    def _e(cls, v):
        if v in (None, ""):
            return None
        if not ISO_DATE.match(v) or planner.parse_date(v) is None:
            raise ValueError("invalid date")
        return v


def _clean_text(s: str | None, n: int) -> str | None:
    if s is None:
        return None
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s).strip()[:n] or None


def _save_subject(con, username: str, s: SubjectIn, position: int) -> None:
    key = check_key(s.subject)
    subj = catalog.get_subject(key)
    level = s.level if s.level in subj["levels"] else subj["levels"][0]
    target = max(s.target_grade, s.current_grade)
    tb = s.textbook_id
    if tb is not None and not con.execute("SELECT 1 FROM resources r WHERE id=? AND collection='books' AND visible(r.path)", (tb,)).fetchone():
        tb = None
    prev = db.one(con, "SELECT current_grade FROM user_subjects WHERE username=? AND subject=?", (username, key))
    if s.textbook_id is None and not _clean_text(s.textbook_other, 160) and not prev:  # a new subject with no book chosen gets the class textbook, if an admin set one
        cb = con.execute("SELECT r.id FROM class_books c JOIN resources r ON r.path=c.path WHERE c.subject=? AND c.level=? AND r.collection='books' AND visible(r.path)", (key, level)).fetchone()
        tb = cb["id"] if cb else None
    con.execute("""INSERT INTO user_subjects(username, subject, level, current_grade, target_grade, textbook_id, textbook_other, exam_date, position) VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(username, subject) DO UPDATE SET level=excluded.level, current_grade=excluded.current_grade, target_grade=excluded.target_grade,
                   textbook_id=excluded.textbook_id, textbook_other=excluded.textbook_other, exam_date=excluded.exam_date, position=excluded.position""",
                (username, key, level, s.current_grade, target, tb, _clean_text(s.textbook_other, 160), s.exam_date, position))
    if s.covered_units:
        wanted = {u for u in s.covered_units if isinstance(u, str)}
        for t in catalog.topics_for(key, level):
            if t["unit_code"] in wanted:
                # raise to "Introduced" only; anything the student already marked higher stays
                con.execute("""INSERT INTO topic_state(username, subject, topic_code, coverage) VALUES(?,?,?,1)
                               ON CONFLICT(username, subject, topic_code) DO UPDATE SET coverage=MAX(topic_state.coverage, 1)""", (username, key, t["code"]))
    if not prev or prev["current_grade"] != s.current_grade:
        con.execute("INSERT INTO grade_log(username, subject, date, grade, note) VALUES(?,?,?,?,?)", (username, key, planner.today_local().isoformat(), s.current_grade, "setup" if not prev else "update"))


@app.post("/api/setup")
def setup(body: SetupIn, user: User = Depends(current_user)):
    keys = [s.subject for s in body.subjects]
    if len(set(keys)) != len(keys):
        raise HTTPException(422, "Each subject can only be added once")
    with tx_for(user) as con:
        settings = auth.get_settings(con, user.username)
        settings.update(session_month=body.session_month, session_year=body.session_year, weekly_minutes=body.weekly_minutes, exam_start=body.exam_start)
        name = _clean_text(body.display_name, 80)
        con.execute("UPDATE users SET settings=?, onboarded=1, display_name=COALESCE(?, display_name) WHERE username=?", (json.dumps(settings), name, user.username))
        existing = {r["subject"] for r in db.rows(con, "SELECT subject FROM user_subjects WHERE username=?", (user.username,))}
        for gone in existing - set(keys):
            con.execute("DELETE FROM user_subjects WHERE username=? AND subject=?", (user.username, gone))
            con.execute("DELETE FROM tasks WHERE username=? AND subject=? AND status='todo'", (user.username, gone))
        for i, s in enumerate(body.subjects):
            _save_subject(con, user.username, s, i)
        keydates.sync_user(con, user.username)
        summary = planner.generate(con, user.username, keep_pinned=True)
        issues = planner.evaluate(con, user.username)
    return {"me": me_payload(user), "plan": summary, "issues": issues}


class SettingsIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    session_month: Literal["May", "November"] | None = None
    session_year: int | None = Field(default=None, ge=2024, le=2040)
    weekly_minutes: list[int] | None = Field(default=None, min_length=7, max_length=7)
    exam_start: str | None = None
    clear_exam_start: bool = False
    content_deadline: str | None = None
    clear_content_deadline: bool = False
    theme: Literal["auto", "light", "dark"] | None = None
    palette: Literal["ink", "newsprint", "concrete", "indigo"] | None = None


@app.put("/api/settings")
def put_settings(body: SettingsIn, user: User = Depends(current_user)):
    if body.weekly_minutes is not None and any(x < 0 or x > 720 for x in body.weekly_minutes):
        raise HTTPException(422, "Minutes per day must be between 0 and 720")
    if body.exam_start:
        check_date(body.exam_start)
    if body.content_deadline:
        check_date(body.content_deadline)
    plan_keys = ("session_month", "session_year", "weekly_minutes", "exam_start", "content_deadline")
    with tx_for(user) as con:
        settings = auth.get_settings(con, user.username)
        before = json.dumps({k: settings.get(k) for k in plan_keys}, sort_keys=True)
        for k in ("session_month", "session_year", "weekly_minutes", "theme", "palette"):
            v = getattr(body, k)
            if v is not None:
                settings[k] = v
        if body.exam_start:
            settings["exam_start"] = body.exam_start
        elif body.clear_exam_start:
            settings["exam_start"] = None
        if body.content_deadline:
            settings["content_deadline"] = body.content_deadline
        elif body.clear_content_deadline:
            settings["content_deadline"] = None
        name = _clean_text(body.display_name, 80)
        con.execute("UPDATE users SET settings=?, display_name=COALESCE(?, display_name) WHERE username=?", (json.dumps(settings), name, user.username))
        after = json.dumps({k: settings.get(k) for k in plan_keys}, sort_keys=True)
        issues = planner.evaluate(con, user.username)
    return {"me": me_payload(user), "replan_suggested": before != after, "issues": issues}


# ───────────────────────── subjects ─────────────────────────
@app.post("/api/subjects")
def add_subject(body: SubjectIn, user: User = Depends(current_user)):
    with tx_for(user) as con:
        n = con.execute("SELECT COUNT(*) FROM user_subjects WHERE username=?", (user.username,)).fetchone()[0]
        exists = con.execute("SELECT 1 FROM user_subjects WHERE username=? AND subject=?", (user.username, body.subject)).fetchone()
        if n >= 10 and not exists:
            raise HTTPException(422, "You can have at most 10 subjects")
        _save_subject(con, user.username, body, n)
        keydates.sync_user(con, user.username)
    return {"me": me_payload(user), "replan_suggested": True}


class SubjectPatch(BaseModel):
    level: Literal["HL", "SL"] | None = None
    current_grade: int | None = Field(default=None, ge=1, le=7)
    target_grade: int | None = Field(default=None, ge=1, le=7)
    textbook_id: int | None = None
    clear_textbook: bool = False
    textbook_other: str | None = Field(default=None, max_length=160)
    exam_date: str | None = None
    clear_exam_date: bool = False


@app.patch("/api/subjects/{key}")
def patch_subject(key: str, body: SubjectPatch, user: User = Depends(current_user)):
    check_key(key)
    with tx_for(user) as con:
        row = my_subject(con, user.username, key)
        subj = catalog.get_subject(key)
        level = body.level if body.level in subj["levels"] else row["level"]
        cur = body.current_grade or row["current_grade"]
        target = max(body.target_grade or row["target_grade"], cur)
        tb = row["textbook_id"]
        if body.clear_textbook:
            tb = None
        elif body.textbook_id is not None:
            if not con.execute("SELECT 1 FROM resources r WHERE id=? AND collection='books' AND visible(r.path)", (body.textbook_id,)).fetchone():
                raise HTTPException(422, "Unknown textbook")
            tb = body.textbook_id
        exam = row["exam_date"]
        if body.clear_exam_date:
            exam = None
        elif body.exam_date:
            exam = check_date(body.exam_date)
        other = _clean_text(body.textbook_other, 160) if body.textbook_other is not None else row["textbook_other"]
        con.execute("UPDATE user_subjects SET level=?, current_grade=?, target_grade=?, textbook_id=?, textbook_other=?, exam_date=? WHERE id=?", (level, cur, target, tb, other, exam, row["id"]))
        if cur != row["current_grade"]:
            con.execute("INSERT INTO grade_log(username, subject, date, grade, note) VALUES(?,?,?,?,?)", (user.username, key, planner.today_local().isoformat(), cur, "update"))
        changed = (level, cur, target, exam) != (row["level"], row["current_grade"], row["target_grade"], row["exam_date"])
        if level != row["level"]:
            keydates.sync_user(con, user.username)
    _topic_cache.clear()
    return {"ok": True, "replan_suggested": changed}


@app.delete("/api/subjects/{key}")
def delete_subject(key: str, user: User = Depends(current_user)):
    with tx_for(user) as con:
        my_subject(con, user.username, key)
        con.execute("DELETE FROM user_subjects WHERE username=? AND subject=?", (user.username, key))
        con.execute("DELETE FROM tasks WHERE username=? AND subject=? AND status='todo'", (user.username, key))
        con.execute("DELETE FROM topic_state WHERE username=? AND subject=?", (user.username, key))
        keydates.sync_user(con, user.username)
    return {"me": me_payload(user), "replan_suggested": True}


@app.get("/api/subjects/{key}")
def get_subject(key: str, user: User = Depends(current_user)):
    check_key(key)
    with tx_for(user) as con:
        row = my_subject(con, user.username, key)
        profile = planner.load_profile(con, user.username)
        pub = catalog.public_subject(key)
        states = {r["topic_code"]: r for r in db.rows(con, "SELECT * FROM topic_state WHERE username=? AND subject=?", (user.username, key))}
        units = []
        for u in pub["units"]:
            ts = []
            for t in u["topics"]:
                if t["hl_only"] and row["level"] != "HL":
                    continue
                st = states.get(t["code"]) or {}
                ts.append({"code": t["code"], "name": st.get("custom_name") or t["name"], "default_name": t["name"], "hl_only": t["hl_only"], "optional": t["optional"],
                           "enabled": t["default_on"] if st.get("enabled") is None else bool(st["enabled"]), "confidence": st.get("confidence"), "coverage": int(st.get("coverage") or 0)})
            if ts:
                units.append({"code": u["code"], "name": u["name"], "topics": ts})
        if works.supports(key):
            wt = []
            for t in works.as_topics(works.rows_for(con, user.username, key)):
                st = states.get(t["code"]) or {}
                wt.append({"code": t["code"], "name": t["name"], "default_name": t["name"], "hl_only": False, "optional": False, "work": True,
                           "enabled": True if st.get("enabled") is None else bool(st["enabled"]), "confidence": st.get("confidence"), "coverage": int(st.get("coverage") or 0)})
            if wt:
                units.append({"code": works.UNIT["code"], "name": works.UNIT["name"], "topics": wt})
        tb = db.one(con, f"SELECT {search.RES_COLS} FROM resources r WHERE r.id=? AND visible(r.path)", (row["textbook_id"],)) if row["textbook_id"] else None
        done = {r["topic_code"]: r["n"] for r in db.rows(con, "SELECT topic_code, COUNT(*) n FROM tasks WHERE username=? AND subject=? AND status='done' AND topic_code IS NOT NULL GROUP BY 1", (user.username, key))}
        grades = db.rows(con, "SELECT date, grade FROM grade_log WHERE username=? AND subject=? ORDER BY date, id", (user.username, key))
        plan_info = (db.get_meta(con, f"plan:{user.username}", {}) or {}).get("subjects", {}).get(key)
        return {"works_supported": works.supports(key), "subject": {k: pub[k] for k in ("key", "name", "short", "group", "group_name", "levels", "family", "syllabus_from", "note", "generic")},
                "assessment": pub["assessment"].get(row["level"], []), "mine": row, "units": units, "textbook": search.public(tb) if tb else None,
                "path": advice.subject_path(con, user.username, profile, row), "overview": search.subject_overview(con, key, row["level"]),
                "done_by_topic": done, "grades": grades, "plan": plan_info, "exam_date": planner.subject_end(profile, row).isoformat()}


class TopicIn(BaseModel):
    enabled: bool | None = None
    confidence: int | None = Field(default=None, ge=0, le=5)
    coverage: int | None = Field(default=None, ge=0, le=4)
    custom_name: str | None = Field(default=None, max_length=120)


@app.put("/api/subjects/{key}/topics/{code}")
def put_topic(key: str, code: str, body: TopicIn, user: User = Depends(current_user)):
    check_key(key)
    with tx_for(user) as con:
        row = my_subject(con, user.username, key)
        if code not in {t["code"] for t in works.topics_for(con, user.username, key, row["level"])}:
            raise HTTPException(404, "Unknown topic")
        st = db.one(con, "SELECT * FROM topic_state WHERE username=? AND subject=? AND topic_code=?", (user.username, key, code)) or {}
        enabled = st.get("enabled") if body.enabled is None else int(body.enabled)
        conf = st.get("confidence") if body.confidence is None else (body.confidence or None)
        name = st.get("custom_name") if body.custom_name is None else _clean_text(body.custom_name, 120)
        cov = int(st.get("coverage") or 0) if body.coverage is None else body.coverage
        con.execute("""INSERT INTO topic_state(username, subject, topic_code, enabled, confidence, custom_name, coverage) VALUES(?,?,?,?,?,?,?)
                       ON CONFLICT(username, subject, topic_code) DO UPDATE SET enabled=excluded.enabled, confidence=excluded.confidence, custom_name=excluded.custom_name, coverage=excluded.coverage""",
                    (user.username, key, code, enabled, conf, name, cov))
    return {"ok": True}


class CoverageBulk(BaseModel):
    level: int = Field(ge=0, le=4)
    unit: str | None = Field(default=None, max_length=20)  # a unit code, or null for the whole subject


@app.put("/api/subjects/{key}/coverage")
def put_coverage_bulk(key: str, body: CoverageBulk, user: User = Depends(current_user)):
    """Set the checklist level for every topic in a unit (or the whole subject) in one go."""
    check_key(key)
    with tx_for(user) as con:
        row = my_subject(con, user.username, key)
        topics = [t for t in works.topics_for(con, user.username, key, row["level"]) if body.unit is None or t["unit_code"] == body.unit]
        if not topics:
            raise HTTPException(404, "Unknown unit")
        for t in topics:
            con.execute("""INSERT INTO topic_state(username, subject, topic_code, coverage) VALUES(?,?,?,?)
                           ON CONFLICT(username, subject, topic_code) DO UPDATE SET coverage=excluded.coverage""", (user.username, key, t["code"], body.level))
    return {"ok": True, "topics": len(topics)}


_topic_cache: dict[tuple, tuple[float, dict, access.Policy]] = {}


@app.get("/api/subjects/{key}/topics/{code}/resources")
def topic_resources(key: str, code: str, user: User = Depends(current_user)):
    check_key(key)
    with ro_for(user) as con:
        row = my_subject(con, user.username, key)
        topic = next((t for t in works.topics_for(con, user.username, key, row["level"]) if t["code"] == code), None)
        if not topic:
            raise HTTPException(404, "Unknown topic")
        if topic.get("work"):
            w = db.one(con, "SELECT * FROM works WHERE id=? AND username=?", (topic["work_id"], user.username))
            return {"notes": works.guides(con, w["title"], w.get("author")), "yours": [works.as_resource(w)] if w["stored_name"] else [],
                    "textbook": [], "videos": [], "questions": [], "pages": []}
        # Per person, and only while their FileBrowser access is unchanged: the lists hold only files this person may see.
        ck, pol = (user.username, key, row["level"], code, row["textbook_id"]), access.policy(user.username)
        hit = _topic_cache.get(ck)
        if hit and hit[2] == pol and time.time() - hit[0] < 1800:
            return hit[1]
        data = search.topic_resources(con, key, row["level"], topic, row["textbook_id"])
    if len(_topic_cache) > 3000:
        _topic_cache.clear()
    if any(data.values()):
        _topic_cache[ck] = (time.time(), data, pol)
    return data


# ───────────────────────── my works (language subjects) ─────────────────────────
def _work(con, username: str, wid: int) -> dict:
    w = db.one(con, "SELECT * FROM works WHERE id=? AND username=?", (wid, username))
    if not w:
        raise HTTPException(404, "Work not found")
    return w


def _work_meta(title: str | None, author: str | None, kind: str | None, part: str | None, notes: str | None) -> dict:
    out = {}
    if title is not None:
        t = _clean_text(title, 160)
        if not t:
            raise HTTPException(422, "Give the work a title")
        out["title"] = t
    if author is not None:
        out["author"] = _clean_text(author, 120)
    if kind is not None:
        if kind not in works.KINDS:
            raise HTTPException(422, "Unknown kind of work")
        out["kind"] = kind
    if part is not None:
        if part not in works.PARTS:
            raise HTTPException(422, "Unknown part of the course")
        out["part"] = part
    if notes is not None:
        out["notes"] = _clean_text(notes, 2000)
    return out


async def _read_upload(request: Request) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > works.MAX_BYTES:
            raise HTTPException(413, f"That file is larger than {works.MAX_BYTES // (1024 * 1024)} MB. Try a smaller copy (for example without images).")
    return bytes(data)


def _accept_file(con, username: str, data: bytes, filename: str | None, replacing: int = 0) -> tuple[str, str, int, str]:
    ext = works.sniff(data)
    if not ext:
        raise HTTPException(415, "Upload a PDF, EPUB, Word (.docx) or plain-text file.")
    if works.used_bytes(con, username) - replacing + len(data) > works.QUOTA_BYTES:
        raise HTTPException(413, f"Your uploads would go over {works.QUOTA_BYTES // (1024 * 1024)} MB. Delete a file you no longer need first.")
    name = re.sub(r"[^\w .,()&'-]", "_", (filename or f"work.{ext}"))[:120] or f"work.{ext}"
    return works.store(username, data, ext), ext, len(data), name


@app.get("/api/subjects/{key}/works")
def list_works(key: str, user: User = Depends(current_user)):
    check_key(key)
    with ro_for(user) as con:
        my_subject(con, user.username, key)
        if not works.supports(key):
            raise HTTPException(404, "Works are only for language subjects")
        rows = works.rows_for(con, user.username, key)
        states = {r["topic_code"]: r for r in db.rows(con, "SELECT topic_code, coverage FROM topic_state WHERE username=? AND subject=?", (user.username, key))}
        out = []
        for r in rows:
            p = works.public(con, r)
            p["coverage"] = int((states.get(p["code"]) or {}).get("coverage") or 0)
            out.append(p)
        return {"works": out, "kinds": works.KINDS, "parts": works.PARTS, "max_mb": works.MAX_BYTES // (1024 * 1024),
                "used_mb": round(works.used_bytes(con, user.username) / 1048576, 1), "quota_mb": works.QUOTA_BYTES // 1048576}


@app.post("/api/subjects/{key}/works")
async def add_work(key: str, request: Request, title: str = Query(max_length=200), author: str | None = Query(default=None, max_length=200),
                   kind: str = Query(default="other", max_length=20), part: str = Query(default="undecided", max_length=20),
                   filename: str | None = Query(default=None, max_length=200), user: User = Depends(current_user)):
    """Add a work. The request body is the file itself (optional: a work can be added without a copy)."""
    check_key(key)
    meta = _work_meta(title, author, kind, part, None)
    data = await _read_upload(request)
    with tx_for(user) as con:
        my_subject(con, user.username, key)
        if not works.supports(key):
            raise HTTPException(404, "Works are only for language subjects")
        if con.execute("SELECT COUNT(*) FROM works WHERE username=?", (user.username,)).fetchone()[0] >= works.MAX_WORKS:
            raise HTTPException(422, f"You can keep up to {works.MAX_WORKS} works. Remove one first.")
        stored = (None, None, None, None)
        if data:
            stored = _accept_file(con, user.username, data, filename)
        try:
            cur = con.execute("""INSERT INTO works(username, subject, title, author, kind, part, stored_name, file_ext, file_size, file_name, created_at)
                                 VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (user.username, key, meta["title"], meta.get("author"), meta["kind"], meta["part"], *stored, now_iso()))
        except Exception:
            works.remove_file(user.username, stored[0])
            raise
        w = db.one(con, "SELECT * FROM works WHERE id=?", (cur.lastrowid,))
        return {"work": works.public(con, w), "replan_suggested": True}


class WorkPatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    author: str | None = Field(default=None, max_length=200)
    kind: str | None = Field(default=None, max_length=20)
    part: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=2000)


@app.patch("/api/works/{wid}")
def patch_work(wid: int, body: WorkPatch, user: User = Depends(current_user)):
    meta = _work_meta(body.title, body.author, body.kind, body.part, body.notes)
    with tx_for(user) as con:
        _work(con, user.username, wid)
        if meta:
            con.execute(f"UPDATE works SET {','.join(k + '=?' for k in meta)} WHERE id=?", (*meta.values(), wid))
        return {"work": works.public(con, _work(con, user.username, wid))}


@app.put("/api/works/{wid}/file")
async def put_work_file(wid: int, request: Request, filename: str | None = Query(default=None, max_length=200), user: User = Depends(current_user)):
    data = await _read_upload(request)
    if not data:
        raise HTTPException(422, "No file received")
    with tx_for(user) as con:
        w = _work(con, user.username, wid)
        stored = _accept_file(con, user.username, data, filename, replacing=w["file_size"] or 0)
        con.execute("UPDATE works SET stored_name=?, file_ext=?, file_size=?, file_name=? WHERE id=?", (*stored, wid))
        old = w["stored_name"]
        out = works.public(con, _work(con, user.username, wid))
    works.remove_file(user.username, old)
    return {"work": out}


@app.delete("/api/works/{wid}/file")
def delete_work_file(wid: int, user: User = Depends(current_user)):
    with tx_for(user) as con:
        w = _work(con, user.username, wid)
        con.execute("UPDATE works SET stored_name=NULL, file_ext=NULL, file_size=NULL, file_name=NULL WHERE id=?", (wid,))
    works.remove_file(user.username, w["stored_name"])
    return {"ok": True}


@app.delete("/api/works/{wid}")
def delete_work(wid: int, user: User = Depends(current_user)):
    with tx_for(user) as con:
        w = _work(con, user.username, wid)
        code = f"W{wid}"
        con.execute("DELETE FROM works WHERE id=?", (wid,))
        con.execute("DELETE FROM topic_state WHERE username=? AND subject=? AND topic_code=?", (user.username, w["subject"], code))
        con.execute("DELETE FROM tasks WHERE username=? AND subject=? AND topic_code=? AND status='todo'", (user.username, w["subject"], code))
    works.remove_file(user.username, w["stored_name"])
    return {"ok": True, "replan_suggested": True}


@app.get("/api/works/{wid}/file")
def get_work_file(wid: int, user: User = Depends(current_user)):
    with ro_for(user) as con:
        w = _work(con, user.username, wid)
    path = works.file_path(user.username, w["stored_name"]) if w["stored_name"] else None
    if not path:
        raise HTTPException(404, "No file for this work")
    ext = w["file_ext"]
    name = re.sub(r'[\r\n"\\/]', " ", w["file_name"] or f"work.{ext}")[:150]
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if ext in works.INLINE:
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; object-src 'self'; frame-ancestors 'self'; sandbox"
        return FileResponse(path, media_type=works.INLINE[ext], filename=name, content_disposition_type="inline", headers=headers)
    headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return FileResponse(path, media_type=works.DOWNLOAD.get(ext, "application/octet-stream"), filename=name, content_disposition_type="attachment", headers=headers)


@app.get("/api/subjects/{key}/papers")
def subject_papers(key: str, user: User = Depends(current_user)):
    check_key(key)
    with ro_for(user) as con:
        row = my_subject(con, user.username, key)
        return {"papers": search.past_papers(con, key, row["level"], user.username)}


class AttemptIn(BaseModel):
    score: float | None = Field(default=None, ge=0, le=1000)
    max_score: float | None = Field(default=None, gt=0, le=1000)
    note: str | None = Field(default=None, max_length=300)
    date: str | None = None


@app.post("/api/papers/{rid}/attempts")
def add_attempt(rid: int, body: AttemptIn, user: User = Depends(current_user)):
    if body.score is not None and body.max_score is not None and body.score > body.max_score:
        raise HTTPException(422, "Score cannot be higher than the maximum")
    d = check_date(body.date) if body.date else planner.today_local().isoformat()
    with tx_for(user) as con:
        if not con.execute("SELECT 1 FROM resources r WHERE id=? AND visible(r.path)", (rid,)).fetchone():
            raise HTTPException(404, "Unknown paper")
        cur = con.execute("INSERT INTO paper_attempts(username, resource_id, date, score, max_score, note) VALUES(?,?,?,?,?,?)", (user.username, rid, d, body.score, body.max_score, _clean_text(body.note, 300)))
        return {"id": cur.lastrowid}


@app.delete("/api/attempts/{aid}")
def delete_attempt(aid: int, user: User = Depends(current_user)):
    with tx_for(user) as con:
        n = con.execute("DELETE FROM paper_attempts WHERE id=? AND username=?", (aid, user.username)).rowcount
    if not n:
        raise HTTPException(404, "Not found")
    return {"ok": True}


# ───────────────────────── plan ─────────────────────────
def _created(before: dict, after: dict) -> list[dict]:
    """Issues that a change introduced or made worse."""
    old = {i["ident"]: i for i in before["issues"] + before["dismissed"]}
    out = []
    for i in after["issues"]:
        prev = old.get(i["ident"])
        if prev is None or i.get("amount", 0) > prev.get("amount", 0):
            out.append(i)
    return out


@app.get("/api/dashboard")
def dashboard(user: User = Depends(current_user)):
    today = planner.today_local()
    with tx_for(user) as con:
        st = planner.stats(con, user.username, today)
        tasks = db.rows(con, "SELECT * FROM tasks WHERE username=? AND date=? ORDER BY status='todo' DESC, sort, id", (user.username, today.isoformat()))
        overdue = db.rows(con, "SELECT * FROM tasks WHERE username=? AND date<? AND status='todo' ORDER BY date DESC, sort LIMIT 30", (user.username, today.isoformat()))
        upcoming = db.rows(con, "SELECT date, SUM(minutes) m, COUNT(*) n FROM tasks WHERE username=? AND date>? AND date<=? AND status='todo' GROUP BY date ORDER BY date",
                           (user.username, today.isoformat(), (today + timedelta(days=7)).isoformat()))
        issues = planner.evaluate(con, user.username, today)
        last_grade = con.execute("SELECT MAX(date) FROM grade_log WHERE username=?", (user.username,)).fetchone()[0]
        profile = planner.load_profile(con, user.username)
        cap = planner.capacity_map(con, user.username, profile, today, today + timedelta(days=7))
        horizon = (today + timedelta(days=21)).isoformat()
        coming = [event_public(e) for e in profile["events"] if today.isoformat() <= e["date"] <= horizon]
        subs = []
        for s in profile["subjects"]:
            c = catalog.get_subject(s["subject"]) or {}
            p = st["subjects"].get(s["subject"], {"planned": 0, "done": 0, "todo_tasks": 0, "done_tasks": 0})
            subs.append({"key": s["subject"], "short": c.get("short", s["subject"]), "name": c.get("name", s["subject"]), "level": s["level"], "current": s["current_grade"], "target": s["target_grade"], **p})
    checkin = bool(last_grade) and (today - (planner.parse_date(last_grade) or today)).days >= 21
    return {"stats": st, "today": [task_public(t) for t in tasks], "overdue": [task_public(t) for t in overdue],
            "upcoming": [{"date": u["date"], "minutes": u["m"], "tasks": u["n"], "capacity": cap.get(planner.parse_date(u["date"]), 0)} for u in upcoming],
            "capacity_today": cap.get(today, 0), "issues": issues["issues"][:6], "issue_count": len(issues["issues"]), "subjects": subs,
            "tip": advice.tip_of_the_day(today.toordinal()), "checkin_due": checkin, "events": coming}


@app.get("/api/plan")
def get_plan(start: str | None = None, days: int = Query(default=7, ge=1, le=120), user: User = Depends(current_user)):
    today = planner.today_local()
    d0 = planner.parse_date(check_date(start)) if start else today - timedelta(days=today.weekday())
    d1 = d0 + timedelta(days=days - 1)
    with tx_for(user) as con:
        profile = planner.load_profile(con, user.username)
        tasks = db.rows(con, "SELECT * FROM tasks WHERE username=? AND date>=? AND date<=? ORDER BY date, sort, id", (user.username, d0.isoformat(), d1.isoformat()))
        cap = planner.capacity_map(con, user.username, profile, d0, d1)
        overrides = {r["date"]: r for r in db.rows(con, "SELECT date, minutes, note FROM day_overrides WHERE username=? AND date>=? AND date<=?", (user.username, d0.isoformat(), d1.isoformat()))}
        issues = planner.evaluate(con, user.username, today)
        meta = db.get_meta(con, f"plan:{user.username}", {})
        first_last = con.execute("SELECT MIN(date), MAX(date), COUNT(*) FROM tasks WHERE username=? AND status='todo'", (user.username,)).fetchone()
        subject_ends = {s["subject"]: (planner.subject_end(profile, s) + timedelta(days=1)).isoformat() for s in profile["subjects"]}
        events = [event_public(e) for e in profile["events"] if d0.isoformat() <= e["date"] <= d1.isoformat()]
    day_list = []
    d = d0
    while d <= d1:
        ds = d.isoformat()
        day_list.append({"date": ds, "capacity": cap[d], "override": ds in overrides, "note": (overrides.get(ds) or {}).get("note"), "default": profile["week"][d.weekday()]})
        d += timedelta(days=1)
    return {"start": d0.isoformat(), "days": day_list, "tasks": [task_public(t) for t in tasks], "issues": issues["issues"], "dismissed": issues["dismissed"], "today": today.isoformat(),
            "exam_start": profile["exam_start"].isoformat(), "exam_dates": subject_ends, "events": events, "summary": meta, "span": {"first": first_last[0], "last": first_last[1], "todo": first_last[2]}}


class ReplanIn(BaseModel):
    keep_pinned: bool = True


@app.post("/api/plan/replan")
def replan(body: ReplanIn, user: User = Depends(current_user)):
    auth.rate_limit(user.username, "replan", 30, 3600)
    with tx_for(user) as con:
        summary = planner.generate(con, user.username, keep_pinned=body.keep_pinned)
        issues = planner.evaluate(con, user.username)
    return {"summary": summary, "issues": issues["issues"], "dismissed": issues["dismissed"]}


@app.get("/api/plan/brief")
def plan_brief(user: User = Depends(current_user)):
    """Everything needed to write a plan by hand (time per day, checklist, unused papers, key dates)."""
    with tx_for(user) as con:
        out = planfile.brief(con, user.username)
    return JSONResponse(out, headers={"Content-Disposition": f'attachment; filename="ibgod-brief-{user.username}.json"'})


@app.get("/api/plan/export")
def plan_export(user: User = Depends(current_user)):
    with tx_for(user) as con:
        out = planfile.export(con, user.username)
    return JSONResponse(out, headers={"Content-Disposition": f'attachment; filename="ibgod-plan-{user.username}.json"'})


@app.post("/api/plan/import")
async def plan_import(request: Request, dry_run: bool = False, user: User = Depends(current_user)):
    """Load a hand-made plan file. With dry_run, only check it and report what would change."""
    auth.rate_limit(user.username, "plan-import", 30, 3600)
    raw = await request.body()
    if len(raw) > 3_000_000:
        raise HTTPException(413, "The plan file is too large (3 MB at most)")
    try:
        plan = json.loads(raw)
    except ValueError:
        raise HTTPException(422, "The file is not valid JSON")
    with tx_for(user) as con:
        try:
            if dry_run:
                res = planfile.check(con, user.username, plan)
                replaced = con.execute("SELECT COUNT(*) FROM tasks WHERE username=? AND status='todo' AND origin<>'manual'", (user.username,)).fetchone()[0]
                return {"ok": not res["errors"], "errors": res["errors"][:50], "error_count": len(res["errors"]), "warnings": res["warnings"][:50],
                        "warning_count": len(res["warnings"]), "summary": {**res["summary"], "replaces": replaced}}
            res = planfile.load(con, user.username, plan)
        except planfile.PlanError as e:
            raise HTTPException(422, "The plan file has problems: " + "; ".join(e.errors[:3]) + (f" (and {len(e.errors) - 3} more)" if len(e.errors) > 3 else ""))
        issues = planner.evaluate(con, user.username)
    return {"ok": True, "summary": res, "issues": issues["issues"], "dismissed": issues["dismissed"], "me": me_payload(user)}


class PlanModeIn(BaseModel):
    mode: Literal["auto", "custom"]


@app.post("/api/plan/mode")
def plan_mode(body: PlanModeIn, user: User = Depends(current_user)):
    """Switch between the automatic planner and a hand-made plan. Going back to automatic rebuilds the plan."""
    with tx_for(user) as con:
        planfile.set_mode(con, user.username, body.mode)
        summary = planner.generate(con, user.username, keep_pinned=True) if body.mode == "auto" else None
        issues = planner.evaluate(con, user.username)
    return {"me": me_payload(user), "summary": summary, "issues": issues["issues"], "dismissed": issues["dismissed"]}


class ClearIn(BaseModel):
    reset_topics: bool = False


@app.post("/api/plan/clear")
def clear_plan(body: ClearIn, user: User = Depends(current_user)):
    """Start from scratch: remove every task (done, skipped, planned, manual). Subjects, grades, time settings and day-offs stay."""
    with tx_for(user) as con:
        n = con.execute("DELETE FROM tasks WHERE username=?", (user.username,)).rowcount
        con.execute("DELETE FROM dismissed_issues WHERE username=?", (user.username,))
        con.execute("DELETE FROM meta WHERE key=?", (f"plan:{user.username}",))
        if body.reset_topics:
            con.execute("UPDATE topic_state SET coverage=0, confidence=NULL WHERE username=?", (user.username,))
        after = planner.evaluate(con, user.username)
    return {"removed": n, "issues": after["issues"], "dismissed": after["dismissed"]}


class TaskIn(BaseModel):
    date: str
    title: str = Field(min_length=1, max_length=200)
    minutes: int = Field(ge=5, le=600)
    subject: str | None = Field(default=None, max_length=80)
    detail: str | None = Field(default=None, max_length=600)
    kind: Literal["custom", "learn", "practice", "review", "paper", "mixed", "coursework"] = "custom"
    resource_id: int | None = None


@app.post("/api/tasks")
def add_task(body: TaskIn, user: User = Depends(current_user)):
    check_date(body.date)
    with tx_for(user) as con:
        if body.subject:
            check_key(body.subject)
            my_subject(con, user.username, body.subject)
        if con.execute("SELECT COUNT(*) FROM tasks WHERE username=?", (user.username,)).fetchone()[0] > 20000:
            raise HTTPException(422, "Task limit reached")
        meta: dict = {}
        if body.resource_id is not None:
            r = db.one(con, "SELECT id, pair_id FROM resources r WHERE id=? AND visible(r.path)", (body.resource_id,))
            if r:
                meta = {"resources": [r["id"]], "markschemes": [r["pair_id"]] if r["pair_id"] else []}
        before = planner.evaluate(con, user.username)
        cur = con.execute("INSERT INTO tasks(username,subject,kind,title,detail,topic_code,date,minutes,status,pinned,origin,meta,sort,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (user.username, body.subject, body.kind, _clean_text(body.title, 200) or "Task", _clean_text(body.detail, 600), None, body.date, body.minutes, "todo", 1, "manual",
                           json.dumps(meta), planner.KIND_ORDER.get(body.kind, 8), now_iso()))
        after = planner.evaluate(con, user.username)
        task = db.one(con, "SELECT * FROM tasks WHERE id=?", (cur.lastrowid,))
    return {"task": task_public(task), "issues": after["issues"], "dismissed": after["dismissed"], "created": _created(before, after)}


class TaskPatch(BaseModel):
    date: str | None = None
    minutes: int | None = Field(default=None, ge=5, le=600)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    detail: str | None = Field(default=None, max_length=600)
    status: Literal["todo", "done", "skipped"] | None = None
    rating: Literal["hard", "ok", "easy"] | None = None
    pinned: bool | None = None


@app.patch("/api/tasks/{tid}")
def patch_task(tid: int, body: TaskPatch, user: User = Depends(current_user)):
    if body.date:
        check_date(body.date)
    with tx_for(user) as con:
        t = db.one(con, "SELECT * FROM tasks WHERE id=? AND username=?", (tid, user.username))
        if not t:
            raise HTTPException(404, "Task not found")
        before = planner.evaluate(con, user.username)
        sets, params = [], []
        if body.date and body.date != t["date"]:
            sets += ["date=?", "pinned=1"]
            params.append(body.date)
        if body.minutes and body.minutes != t["minutes"]:
            sets += ["minutes=?", "pinned=1"]
            params.append(body.minutes)
        if body.title is not None:
            sets.append("title=?")
            params.append(_clean_text(body.title, 200) or t["title"])
        if body.detail is not None:
            sets.append("detail=?")
            params.append(_clean_text(body.detail, 600))
        if body.pinned is not None and "pinned=1" not in sets:
            sets.append("pinned=?")
            params.append(int(body.pinned))
        extra_task = None
        if body.status and body.status != t["status"]:
            sets += ["status=?", "done_at=?"]
            params += [body.status, now_iso() if body.status == "done" else None]
            if body.status == "done" and t["topic_code"] and t["subject"] and t["kind"] in ("learn", "practice") and not t["topic_code"].startswith("unit:"):
                # Finishing the work moves the topic up the checklist (never down), so a cleared plan does not re-teach it.
                floor = 2 if t["kind"] == "learn" else (3 if body.rating != "hard" else 2)
                con.execute("""INSERT INTO topic_state(username, subject, topic_code, coverage) VALUES(?,?,?,?)
                               ON CONFLICT(username, subject, topic_code) DO UPDATE SET coverage=MAX(topic_state.coverage, excluded.coverage)""", (user.username, t["subject"], t["topic_code"], floor))
            if body.status == "done" and t["topic_code"] and t["subject"] and body.rating in ("hard", "easy"):
                st = db.one(con, "SELECT confidence FROM topic_state WHERE username=? AND subject=? AND topic_code=?", (user.username, t["subject"], t["topic_code"]))
                conf = (st or {}).get("confidence") or 3
                conf = max(1, conf - 1) if body.rating == "hard" else min(5, conf + 1)
                con.execute("""INSERT INTO topic_state(username, subject, topic_code, confidence) VALUES(?,?,?,?)
                               ON CONFLICT(username, subject, topic_code) DO UPDATE SET confidence=excluded.confidence""", (user.username, t["subject"], t["topic_code"], conf))
                if body.rating == "hard":
                    when = (planner.today_local() + timedelta(days=2)).isoformat()
                    base = re.sub(r"^(Learn|Practise|Review): ", "", t["title"])
                    cur = con.execute("INSERT INTO tasks(username,subject,kind,title,detail,topic_code,date,minutes,status,pinned,origin,meta,sort,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                      (user.username, t["subject"], "review", f"Review: {base}", "Extra review because this felt hard. Closed-book retrieval first, then fix the gaps.", t["topic_code"], when, 20,
                                       "todo", 0, "auto", json.dumps({"phase": "review", "n": 9}), 0, now_iso()))
                    extra_task = cur.lastrowid
        if sets:
            con.execute(f"UPDATE tasks SET {','.join(dict.fromkeys(sets))} WHERE id=?", (*params, tid))
        after = planner.evaluate(con, user.username)
        t = db.one(con, "SELECT * FROM tasks WHERE id=?", (tid,))
        extra = db.one(con, "SELECT * FROM tasks WHERE id=?", (extra_task,)) if extra_task else None
    return {"task": task_public(t), "extra": task_public(extra) if extra else None, "issues": after["issues"], "dismissed": after["dismissed"], "created": _created(before, after)}


@app.delete("/api/tasks/{tid}")
def delete_task(tid: int, user: User = Depends(current_user)):
    with tx_for(user) as con:
        n = con.execute("DELETE FROM tasks WHERE id=? AND username=?", (tid, user.username)).rowcount
        if not n:
            raise HTTPException(404, "Task not found")
        after = planner.evaluate(con, user.username)
    return {"ok": True, "issues": after["issues"], "dismissed": after["dismissed"]}


class DayIn(BaseModel):
    minutes: int = Field(ge=0, le=720)
    note: str | None = Field(default=None, max_length=120)


@app.put("/api/days/{day}")
def put_day(day: str, body: DayIn, user: User = Depends(current_user)):
    check_date(day)
    with tx_for(user) as con:
        before = planner.evaluate(con, user.username)
        con.execute("INSERT INTO day_overrides(username, date, minutes, note) VALUES(?,?,?,?) ON CONFLICT(username, date) DO UPDATE SET minutes=excluded.minutes, note=excluded.note",
                    (user.username, day, body.minutes, _clean_text(body.note, 120)))
        after = planner.evaluate(con, user.username)
    return {"ok": True, "issues": after["issues"], "dismissed": after["dismissed"], "created": _created(before, after)}


@app.delete("/api/days/{day}")
def delete_day(day: str, user: User = Depends(current_user)):
    check_date(day)
    with tx_for(user) as con:
        before = planner.evaluate(con, user.username)
        con.execute("DELETE FROM day_overrides WHERE username=? AND date=?", (user.username, day))
        after = planner.evaluate(con, user.username)
    return {"ok": True, "issues": after["issues"], "dismissed": after["dismissed"], "created": _created(before, after)}


# ───────────────────────── key dates ─────────────────────────
EVENT_KINDS = Literal["test", "deadline", "exam", "event"]
DEFAULT_PREP = {"test": 90, "deadline": 120, "exam": 0, "event": 0}


class EventIn(BaseModel):
    date: str
    kind: EVENT_KINDS = "test"
    title: str = Field(min_length=1, max_length=160)
    subject: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=300)
    prep_minutes: int | None = Field(default=None, ge=0, le=1200)


class EventPatch(BaseModel):
    date: str | None = None
    kind: EVENT_KINDS | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    subject: str | None = Field(default=None, max_length=80)
    clear_subject: bool = False
    note: str | None = Field(default=None, max_length=300)
    prep_minutes: int | None = Field(default=None, ge=0, le=1200)


def event_public(e: dict) -> dict:
    return {"id": e["id"], "date": e["date"], "kind": e["kind"], "subject": e["subject"], "subject_name": subject_label(e["subject"]) if e["subject"] else None,
            "title": e["title"], "note": e["note"], "prep_minutes": e["prep_minutes"], "school": bool(e.get("core_id")), "edited": e.get("core_state") == "edited",
            "topics": _event_topics(e)}


def _event_topics(e: dict) -> list[dict]:
    names = keydates.topic_names(e["subject"]) if e["subject"] and e.get("topics") else {}
    return [{"code": c, "name": names[c]} for c in json.loads(e["topics"] or "[]") if c in names]


def _event_subject(con, username: str, key: str | None) -> str | None:
    if not key:
        return None
    check_key(key)
    my_subject(con, username, key)
    return key


def _drop_event_prep(con, username: str, event_id: int) -> None:
    """Planned (not done, not hand-made) preparation for a date that changed or was deleted; a re-plan rebuilds it."""
    for t in db.rows(con, "SELECT id, meta FROM tasks WHERE username=? AND status='todo' AND origin='auto'", (username,)):
        if json.loads(t["meta"] or "{}").get("event") == event_id:
            con.execute("DELETE FROM tasks WHERE id=?", (t["id"],))


@app.get("/api/events")
def list_events(user: User = Depends(current_user)):
    with ro_for(user) as con:
        rows = db.rows(con, "SELECT * FROM events WHERE username=? ORDER BY date, id", (user.username,))
    return {"events": [event_public(e) for e in rows], "today": planner.today_local().isoformat()}


@app.post("/api/events")
def add_event(body: EventIn, user: User = Depends(current_user)):
    check_date(body.date)
    with tx_for(user) as con:
        subject = _event_subject(con, user.username, body.subject)
        if con.execute("SELECT COUNT(*) FROM events WHERE username=?", (user.username,)).fetchone()[0] >= 400:
            raise HTTPException(422, "You have 400 dates already. Delete some old ones first.")
        prep = DEFAULT_PREP[body.kind] if body.prep_minutes is None else body.prep_minutes
        cur = con.execute("INSERT INTO events(username, date, kind, subject, title, note, prep_minutes, created_at) VALUES(?,?,?,?,?,?,?,?)",
                          (user.username, body.date, body.kind, subject, _clean_text(body.title, 160) or "Key date", _clean_text(body.note, 300), prep, now_iso()))
        e = db.one(con, "SELECT * FROM events WHERE id=?", (cur.lastrowid,))
        after = planner.evaluate(con, user.username)
    return {"event": event_public(e), "issues": after["issues"], "dismissed": after["dismissed"], "replan_suggested": bool(prep) or body.kind == "exam"}


@app.patch("/api/events/{eid}")
def patch_event(eid: int, body: EventPatch, user: User = Depends(current_user)):
    if body.date:
        check_date(body.date)
    with tx_for(user) as con:
        e = db.one(con, "SELECT * FROM events WHERE id=? AND username=?", (eid, user.username))
        if not e:
            raise HTTPException(404, "Date not found")
        subject = None if body.clear_subject else (_event_subject(con, user.username, body.subject) if body.subject else e["subject"])
        new = {"date": body.date or e["date"], "kind": body.kind or e["kind"], "subject": subject, "title": _clean_text(body.title, 160) or e["title"] if body.title is not None else e["title"],
               "note": _clean_text(body.note, 300) if body.note is not None else e["note"], "prep_minutes": e["prep_minutes"] if body.prep_minutes is None else body.prep_minutes}
        con.execute("UPDATE events SET date=?, kind=?, subject=?, title=?, note=?, prep_minutes=?, core_state=CASE WHEN core_id IS NULL THEN NULL ELSE 'edited' END WHERE id=?",
                    (new["date"], new["kind"], new["subject"], new["title"], new["note"], new["prep_minutes"], eid))
        timing = any(new[k] != e[k] for k in ("date", "kind", "subject", "prep_minutes"))
        if timing:
            _drop_event_prep(con, user.username, eid)
        e = db.one(con, "SELECT * FROM events WHERE id=?", (eid,))
        after = planner.evaluate(con, user.username)
    return {"event": event_public(e), "issues": after["issues"], "dismissed": after["dismissed"], "replan_suggested": timing}


@app.delete("/api/events/{eid}")
def delete_event(eid: int, user: User = Depends(current_user)):
    with tx_for(user) as con:
        e = db.one(con, "SELECT * FROM events WHERE id=? AND username=?", (eid, user.username))
        if not e:
            raise HTTPException(404, "Date not found")
        _drop_event_prep(con, user.username, eid)
        con.execute("DELETE FROM events WHERE id=?", (eid,))
        if e["core_id"]:
            con.execute("INSERT OR IGNORE INTO core_dismissed(username, core_id) VALUES(?,?)", (user.username, e["core_id"]))
        after = planner.evaluate(con, user.username)
    return {"ok": True, "issues": after["issues"], "dismissed": after["dismissed"], "replan_suggested": e["kind"] == "exam"}


@app.post("/api/events/restore-school")
def restore_school_events(user: User = Depends(current_user)):
    with tx_for(user) as con:
        # Brings back school dates this student deleted. Dates they edited stay as they are (a hand-made plan may point at them).
        con.execute("DELETE FROM core_dismissed WHERE username=?", (user.username,))
        keydates.sync_user(con, user.username)
        rows = db.rows(con, "SELECT * FROM events WHERE username=? ORDER BY date, id", (user.username,))
        after = planner.evaluate(con, user.username)
    return {"events": [event_public(e) for e in rows], "today": planner.today_local().isoformat(), "issues": after["issues"], "dismissed": after["dismissed"], "replan_suggested": True}


class IssueKey(BaseModel):
    key: str = Field(min_length=1, max_length=200)


@app.post("/api/issues/dismiss")
def dismiss_issue(body: IssueKey, user: User = Depends(current_user)):
    with tx_for(user) as con:
        con.execute("INSERT OR IGNORE INTO dismissed_issues(username, key, dismissed_at) VALUES(?,?,?)", (user.username, body.key, now_iso()))
        after = planner.evaluate(con, user.username)
    return {"issues": after["issues"], "dismissed": after["dismissed"]}


@app.post("/api/issues/restore")
def restore_issue(body: IssueKey, user: User = Depends(current_user)):
    with tx_for(user) as con:
        con.execute("DELETE FROM dismissed_issues WHERE username=? AND key=?", (user.username, body.key))
        after = planner.evaluate(con, user.username)
    return {"issues": after["issues"], "dismissed": after["dismissed"]}


# ───────────────────────── library ─────────────────────────
@app.get("/api/search")
def api_search(q: str = Query(default="", max_length=200), subject: str | None = Query(default=None, max_length=80), collection: str | None = Query(default=None, max_length=30),
               kind: str | None = Query(default=None, max_length=30), level: str | None = Query(default=None, max_length=4), year_from: int | None = Query(default=None, ge=1990, le=2100),
               year_to: int | None = Query(default=None, ge=1990, le=2100), all_languages: bool = False, current_only: bool = False, offset: int = Query(default=0, ge=0, le=600),
               user: User = Depends(current_user)):
    tags = None
    if subject:
        tags = catalog.subject_tags(check_key(subject)) if subject not in ("tok", "ee", "cas") else [subject]
    cols = [collection] if collection and re.fullmatch(r"[a-z_]{2,30}", collection) else None
    kinds = [kind] if kind and re.fullmatch(r"[a-z_]{2,30}", kind) else None
    with ro_for(user) as con:
        out = search.search(con, q, subject_tags=tags, collections=cols, kinds=kinds, level=level if level in ("HL", "SL") else None, year_from=year_from, year_to=year_to,
                            english_only=not all_languages, syllabus="current" if current_only else None, limit=30, offset=offset)
        ids = [r["id"] for r in out["results"]]
        if ids:
            marks = {r["resource_id"]: r["status"] for r in db.rows(con, f"SELECT resource_id, status FROM resource_marks WHERE username=? AND resource_id IN ({','.join('?' * len(ids))})", (user.username, *ids))}
            for r in out["results"]:
                r["mark"] = marks.get(r["id"])
    for r in out["results"]:
        r["subject_name"] = subject_label(r["subject"]) or {"tok": "TOK", "ee": "Extended Essay"}.get(r["subject"] or "", "")
    return out


@app.get("/api/library/overview")
def library_overview(user: User = Depends(current_user)):
    with ro_for(user) as con:
        counts = db.rows(con, "SELECT collection, COUNT(*) n FROM resources r WHERE visible(r.path) GROUP BY collection ORDER BY n DESC")
        general = search.general_docs(con)
        core = {}
        for key in ("tok", "ee"):
            core[key] = [search.public(r) for r in db.rows(con, f"SELECT {search.RES_COLS} FROM resources r WHERE r.subject=? AND visible(r.path) AND (r.lang IS NULL OR r.lang='en') ORDER BY r.collection, r.kind, r.title LIMIT 400", (key,))]
        saved = [search.public(r) for r in db.rows(con, f"""SELECT {search.RES_COLS}, m.status AS mark FROM resource_marks m JOIN resources r ON r.id=m.resource_id
                                                           WHERE m.username=? AND visible(r.path) ORDER BY m.updated_at DESC LIMIT 100""", (user.username,))]
    return {"counts": counts, "general": general, "core": core, "saved": saved}


@app.get("/api/resources")
def resources_by_id(ids: str = Query(max_length=400), user: User = Depends(current_user)):
    try:
        id_list = [int(x) for x in ids.split(",") if x.strip()][:40]
    except ValueError:
        raise HTTPException(422, "Bad ids")
    if not id_list:
        return {"resources": []}
    with ro_for(user) as con:
        rows = db.rows(con, f"SELECT {search.RES_COLS} FROM resources r WHERE r.id IN ({','.join('?' * len(id_list))}) AND visible(r.path)", id_list)
    return {"resources": [search.public(r) for r in rows]}


class MarkIn(BaseModel):
    status: Literal["saved", "done", "none"]


@app.post("/api/resources/{rid}/mark")
def mark_resource(rid: int, body: MarkIn, user: User = Depends(current_user)):
    with tx_for(user) as con:
        if not con.execute("SELECT 1 FROM resources r WHERE id=? AND visible(r.path)", (rid,)).fetchone():
            raise HTTPException(404, "Unknown resource")
        if body.status == "none":
            con.execute("DELETE FROM resource_marks WHERE username=? AND resource_id=?", (user.username, rid))
        else:
            con.execute("INSERT INTO resource_marks(username, resource_id, status, updated_at) VALUES(?,?,?,?) ON CONFLICT(username, resource_id) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at",
                        (user.username, rid, body.status, now_iso()))
    return {"ok": True}


READER_MIN_BYTES = 5_000_000  # smaller PDFs load quickly in the browser's own viewer


@app.get("/api/files/{rid}/open")
def open_file(rid: int, request: Request, raw: bool = False, user: User = Depends(current_user)):
    with ro_for(user) as con:
        r = db.one(con, "SELECT id, path, ext, url_kind, title FROM resources r WHERE id=? AND visible(r.path)", (rid,))
    if not r:
        raise HTTPException(404, "File not found")
    ext_url = search.external_url(r)
    if ext_url:
        return RedirectResponse(ext_url, status_code=302)
    root = config.LIBRARY_ROOT
    full = (root / r["path"]).resolve()
    # The index only ever holds paths found under the library root; verify again before touching the disk.
    if root not in full.parents or full.parts[len(root.parts)] in config.EXCLUDE_TOP or not full.is_file():
        raise HTTPException(404, "File not found")
    ext = (r["ext"] or "").lower()
    name = re.sub(r'[\r\n"\\/]', " ", full.name)[:150]
    # Browsers download a whole PDF before they can show page 500 of it. Big ones open in our reader, which fetches only the pages on screen
    # through ?raw=1 (its own address, so a cached copy of the file is never mistaken for this redirect). The browser keeps any #page=N.
    if ext == "pdf" and not raw and request.headers.get("sec-fetch-mode") == "navigate" and full.stat().st_size >= READER_MIN_BYTES:
        return RedirectResponse(f"/read.html?id={rid}", status_code=302, headers={"Cache-Control": "no-store"})
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; media-src 'self'; object-src 'self'; frame-ancestors 'self'"}
    if ext in INLINE_TYPES:
        return FileResponse(full, media_type=INLINE_TYPES[ext], filename=name, content_disposition_type="inline", headers=headers)
    # Anything that a browser might render or execute is sent as a download only.
    headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return FileResponse(full, media_type="application/octet-stream", filename=name, content_disposition_type="attachment", headers=headers)


@app.get("/api/apps")
def list_apps(request: Request, user: User = Depends(current_user)):
    return {"apps": apps.for_user(user.username, request.headers.get("cookie", ""))}


@app.get("/api/techniques")
def techniques(user: User = Depends(current_user)):
    return {"techniques": TECHNIQUES, "bands": {str(k): {"title": v["title"], "focus": v["focus"], "actions": v["actions"], "mix": v["mix"]} for k, v in GRADE_BANDS.items()}, "families": FAMILY_TIPS}


# ───────────────────────── account data ─────────────────────────
@app.get("/api/export")
def export(user: User = Depends(current_user)):
    out: dict = {"exported_at": now_iso(), "username": user.username}
    with ro_for(user) as con:
        out["profile"] = db.one(con, "SELECT username, display_name, email, created_at, settings FROM users WHERE username=?", (user.username,))
        for table in ("user_subjects", "topic_state", "tasks", "day_overrides", "dismissed_issues", "grade_log", "paper_attempts", "resource_marks", "works", "events", "qb_attempts", "qb_flags", "qb_papers"):
            out[table] = db.rows(con, f"SELECT * FROM {table} WHERE username=?", (user.username,))
    return JSONResponse(out, headers={"Content-Disposition": f'attachment; filename="ibgod-{user.username}.json"'})


class ConfirmIn(BaseModel):
    confirm: Literal["DELETE"]


@app.post("/api/account/delete")
def delete_account(body: ConfirmIn, user: User = Depends(current_user)):
    import shutil
    with tx_for(user) as con:
        con.execute("DELETE FROM users WHERE username=?", (user.username,))
        con.execute("DELETE FROM usage_log WHERE username=?", (user.username,))
        clock.forget(con, user.username)
        con.execute("DELETE FROM meta WHERE key=?", (f"plan:{user.username}",))
    shutil.rmtree(works.user_dir(user.username), ignore_errors=True)  # uploaded works
    auth.forget(user.username)
    return {"ok": True}


# ───────────────────────── admin ─────────────────────────
def admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Admins only")
    return user


@app.get("/api/admin/status")
def admin_status(user: User = Depends(admin)):
    with ro_for(user) as con:
        by_coll = db.rows(con, "SELECT collection, COUNT(*) files, SUM(text_status='done') AS [indexed], SUM(text_status='pending') pending, SUM(text_status='error') errors FROM resources GROUP BY collection ORDER BY files DESC")
        users = db.rows(con, "SELECT username, display_name, onboarded, last_seen, (SELECT COUNT(*) FROM user_subjects s WHERE s.username=u.username) subjects FROM users u ORDER BY last_seen DESC LIMIT 200")
        last = db.get_meta(con, "last_scan", None)
        size = os.path.getsize(config.DB_PATH) if config.DB_PATH.exists() else 0
    return {"index": indexer.status(), "collections": by_coll, "users": users, "last_scan": last, "db_bytes": size, "excluded": sorted(config.EXCLUDE_TOP), "access": access.status()}


@app.post("/api/admin/rescan")
def admin_rescan(user: User = Depends(admin)):
    indexer.start()
    indexer.request_rescan()
    _catalog_cache.clear()
    _topic_cache.clear()
    return {"ok": True}


# ───────────────────────── web app ─────────────────────────
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")


@app.get("/")
def index():
    return FileResponse(config.WEB_DIR / "index.html", media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


class CachedStatic(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if path.startswith("vendor/pdfjs/"):
            response.headers["Cache-Control"] = "private, max-age=86400"
            if path == "vendor/pdfjs/pdf.worker.mjs":  # a worker runs under its own policy: this one decodes scanned pages with WebAssembly and fetches the file
                response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"
        response.headers.setdefault("Cache-Control", "no-cache")
        return response


if config.WEB_DIR.is_dir():
    app.mount("/", CachedStatic(directory=str(config.WEB_DIR), follow_symlink=False), name="web")
