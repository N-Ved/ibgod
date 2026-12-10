"""School key dates for every account: the shared `key_dates` table and the per-student copies in `events`.

app/key_dates*.py hold the data. At start-up load_core() copies it into the table and sync_all() gives each student the
dates that match their subjects and levels. A copy stays 'synced' (follows the school's version) until the student edits
it ('edited': never touched again) or deletes it (listed in core_dismissed: never re-added).
Admin changes (app/admin_dates.py) live in key_date_edits and are applied on top of the files by apply_edits(), so they survive a restart.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from . import catalog, db, planner
from .key_dates import KEY_DATES
from .key_dates_exams import EXAM_DATES
from .key_dates_topics import TEST_TOPICS

DEFAULT_PREP = {"test": 90, "deadline": 120, "exam": 0}
LEGACY_KEY = "keydates_legacy_linked"
LEGACY_LINKS = {
    2: 't-2026-12-18-chem',
    3: 't-2027-01-12-phys-ab',
    4: 't-2027-02-03-aa-hl-2',
    5: 't-2027-02-04-chem-20',
    6: 't-2027-02-12-bm-p2',
    7: 't-2027-02-26-bm-p1',
    8: 't-2027-03-02-chem-11',
    9: 't-2027-03-10-eng-p2',
    10: 't-2027-03-23-phys-cde',
    11: 't-2027-03-24-eng-p1',
    12: 't-2027-04-08-chem-21-22',
    13: 'd-w51-bm-ia-final',
    14: 'd-w51-ee-final',
    15: 'd-2027-01-15-tok-first',
    16: 'd-w04-cas-complete',
    17: 'd-2027-02-05-phys-ia-final',
    19: 'd-w06-aa-ia-final',
    20: 'd-w08-chem-ia-final',
    21: 'd-2027-03-01-cas-reflection',
    22: 'd-2027-03-04-tok-final',
    23: 'd-2027-03-10-ee-tok-upload',
    37: 'd-2026-12-11-psy-ia-final',
    38: 'd-2026-12-11-ai-ia-first',
    39: 'd-w51-bm-ia-final',
    24: 'x-2027-04-27-business-management-hl-sl-paper-1',
    25: 'x-2027-04-28-business-management-sl-paper-2',
    26: 'x-2027-04-28-physics-hl-paper-1',
    27: 'x-2027-04-29-physics-hl-paper-2',
    28: 'x-2027-05-04-ab-initio-swedish-sl-paper-1',
    30: 'x-2027-05-05-chemistry-hl-paper-1',
    31: 'x-2027-05-06-chemistry-hl-paper-2',
    32: 'x-2027-05-06-lang-a-ll-english-sl-paper-1',
    33: 'x-2027-05-07-lang-a-ll-english-hl-sl-paper-2',
    34: 'x-2027-05-13-math-aa-hl-paper-1',
    35: 'x-2027-05-14-math-aa-hl-paper-2',
    36: 'x-2027-05-18-math-aa-hl-paper-3',
    29: 'x-2027-05-05-ab-initio-swedish-sl-paper-2-listening-comprehension',
}
LEGACY_DISMISS = [("admin", "x-2027-05-04-ab-initio-swedish-sl-paper-2-reading-comprehension")]
FIELDS = ("date", "kind", "subject", "title", "note", "prep_minutes", "topics")


def _row(k: dict) -> tuple:
    """A date in the key_dates.py shape (subjects, levels, prep, topics optional) as a key_dates table row."""
    prep = k.get("prep")
    topics = k.get("topics") if "topics" in k else TEST_TOPICS.get(k["id"])
    return (k["id"], k["date"], k["kind"], json.dumps(k["subjects"]) if k.get("subjects") is not None else None,
            json.dumps(k["levels"]) if k.get("levels") is not None else None, k["title"], k.get("note"),
            DEFAULT_PREP.get(k["kind"], 0) if prep is None else prep, json.dumps(topics) if topics else None, k.get("src"))


def load_core(con: sqlite3.Connection) -> int:
    con.execute("DELETE FROM key_dates")
    con.executemany("INSERT INTO key_dates(id,date,kind,subjects,levels,title,note,prep_minutes,topics,src) VALUES(?,?,?,?,?,?,?,?,?,?)", [_row(k) for k in KEY_DATES + EXAM_DATES])
    apply_edits(con)
    return con.execute("SELECT COUNT(*) FROM key_dates").fetchone()[0]


def apply_edits(con: sqlite3.Connection) -> None:
    """Admin changes on top of the data files: custom=1 adds a date, deleted=1 removes a built-in one, other rows override fields of a built-in one."""
    cols = {"date": "date", "kind": "kind", "title": "title", "note": "note", "prep": "prep_minutes"}
    for e in db.rows(con, "SELECT * FROM key_date_edits"):
        f = json.loads(e["fields"] or "{}")
        if e["custom"]:
            con.execute("INSERT OR REPLACE INTO key_dates(id,date,kind,subjects,levels,title,note,prep_minutes,topics,src) VALUES(?,?,?,?,?,?,?,?,?,?)", _row({**f, "id": e["id"], "src": "admin"}))
        elif e["deleted"]:
            con.execute("DELETE FROM key_dates WHERE id=?", (e["id"],))
        else:
            for k, v in f.items():
                if k in cols:
                    con.execute(f"UPDATE key_dates SET {cols[k]}=? WHERE id=?", (v, e["id"]))
                elif k in ("subjects", "levels", "topics"):
                    con.execute(f"UPDATE key_dates SET {k}=? WHERE id=?", (json.dumps(v) if v else None, e["id"]))


def resync_all(con: sqlite3.Connection) -> int:
    """After an admin changed the school list: rebuild the shared table (files + edits) and give every account its dates now."""
    load_core(con)
    return sync_all(con)


def link_legacy(con: sqlite3.Connection) -> int:
    """Once: tie dates entered by hand before this feature to the school's version, so sync does not add them again."""
    if db.get_meta(con, LEGACY_KEY):
        return 0
    n = 0
    for eid, core_id in LEGACY_LINKS.items():
        n += con.execute("UPDATE events SET core_id=?, core_state='edited' WHERE id=? AND core_id IS NULL", (core_id, eid)).rowcount
    for username, core_id in LEGACY_DISMISS:
        con.execute("INSERT OR IGNORE INTO core_dismissed(username, core_id) SELECT ?, ? WHERE EXISTS (SELECT 1 FROM users WHERE username=?)", (username, core_id, username))
    db.set_meta(con, LEGACY_KEY, True)
    return n


def matches(core: dict, user_subjects: list[dict]) -> str | None | bool:
    """The event's subject (None for a date for everyone), or False if this student does not get the date."""
    subjects = json.loads(core["subjects"]) if core["subjects"] else None
    if subjects is None:
        return None if user_subjects else False
    levels = json.loads(core["levels"]) if core["levels"] else None
    for s in user_subjects:
        if s["subject"] in subjects and (levels is None or s["level"] in levels):
            return s["subject"]
    return False


def topic_names(subject: str) -> dict[str, str]:
    return {t["code"]: t["name"] for t in catalog.topics_for(subject, "HL")}


def _drop_prep(con: sqlite3.Connection, username: str, event_id: int) -> None:
    for t in db.rows(con, "SELECT id, meta FROM tasks WHERE username=? AND status='todo' AND origin='auto'", (username,)):
        if json.loads(t["meta"] or "{}").get("event") == event_id:
            con.execute("DELETE FROM tasks WHERE id=?", (t["id"],))


def _want(core: dict, subject: str | None) -> dict:
    topics = (json.loads(core["topics"]).get(subject) if core["topics"] and subject else None) or None
    return {"date": core["date"], "kind": core["kind"], "subject": subject, "title": core["title"], "note": core["note"],
            "prep_minutes": core["prep_minutes"], "topics": json.dumps(topics) if topics else None}


def sync_user(con: sqlite3.Connection, username: str, today: str | None = None) -> bool:
    today = today or planner.today_local().isoformat()
    subs = db.rows(con, "SELECT subject, level FROM user_subjects WHERE username=? ORDER BY position, id", (username,))
    core = {c["id"]: c for c in db.rows(con, "SELECT * FROM key_dates")}
    have = db.rows(con, "SELECT * FROM events WHERE username=? AND core_id IS NOT NULL", (username,))
    owned = {e["core_id"] for e in have}
    gone = {r[0] for r in con.execute("SELECT core_id FROM core_dismissed WHERE username=?", (username,))}
    changed = False
    for e in have:
        if e["core_state"] != "synced":
            c = core.get(e["core_id"])  # an edited date keeps the student's values, but still gets the school's topic list
            want = _want(c, e["subject"])["topics"] if c else None
            if want and not e["topics"]:
                con.execute("UPDATE events SET topics=? WHERE id=?", (want, e["id"]))
                changed = True
            continue
        c = core.get(e["core_id"])
        subject = matches(c, subs) if c else False
        if subject is False:
            if e["date"] >= today:
                _drop_prep(con, username, e["id"])
                con.execute("DELETE FROM events WHERE id=?", (e["id"],))
                changed = True
            continue
        want = _want(c, subject)
        if all(e[k] == want[k] for k in FIELDS):
            continue
        con.execute("UPDATE events SET date=?, kind=?, subject=?, title=?, note=?, prep_minutes=?, topics=? WHERE id=?", (*(want[k] for k in FIELDS), e["id"]))
        if any(e[k] != want[k] for k in ("date", "kind", "subject", "prep_minutes")):
            _drop_prep(con, username, e["id"])
        changed = True
    now = datetime.now().isoformat(timespec="seconds")
    for c in core.values():
        if c["date"] < today or c["id"] in owned or c["id"] in gone:
            continue
        subject = matches(c, subs)
        if subject is False:
            continue
        w = _want(c, subject)
        con.execute("INSERT INTO events(username, date, kind, subject, title, note, prep_minutes, topics, core_id, core_state, created_at) VALUES(?,?,?,?,?,?,?,?,?,'synced',?)",
                    (username, *(w[k] for k in FIELDS), c["id"], now))
        changed = True
    return changed


def sync_all(con: sqlite3.Connection) -> int:
    n = 0
    for r in con.execute("SELECT DISTINCT username FROM user_subjects").fetchall():
        n += sync_user(con, r[0])
    return n


def startup(con: sqlite3.Connection) -> dict:
    return {"core": load_core(con), "linked": link_legacy(con), "users_changed": sync_all(con)}
