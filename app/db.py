"""SQLite storage. One file, WAL mode, a fresh connection per unit of work."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from . import config

SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);

-- ── library index ──
CREATE TABLE IF NOT EXISTS resources(
  id INTEGER PRIMARY KEY,
  path TEXT UNIQUE NOT NULL,
  size INTEGER NOT NULL DEFAULT 0,
  mtime REAL NOT NULL DEFAULT 0,
  ext TEXT,
  collection TEXT,
  kind TEXT,
  subject TEXT,
  level TEXT,
  title TEXT,
  year INTEGER,
  session TEXT,
  paper TEXT,
  tz TEXT,
  lang TEXT,
  publisher TEXT,
  topic_code TEXT,
  unit_name TEXT,
  syllabus TEXT,
  note TEXT,
  pages INTEGER,
  text_status TEXT NOT NULL DEFAULT 'pending',
  url_kind TEXT NOT NULL DEFAULT 'file',
  pair_id INTEGER,
  pair_key TEXT,
  chunk_lo INTEGER,
  chunk_hi INTEGER,
  seen INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS res_subject ON resources(subject, collection, kind);
CREATE INDEX IF NOT EXISTS res_coll ON resources(collection, kind);
CREATE INDEX IF NOT EXISTS res_status ON resources(text_status);
CREATE INDEX IF NOT EXISTS res_pair ON resources(pair_key);
CREATE VIRTUAL TABLE IF NOT EXISTS res_fts USING fts5(title, words, tokenize='porter unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(text, stag, ctag, resource_id UNINDEXED, page UNINDEXED, tokenize='porter unicode61 remove_diacritics 2');

-- ── people ──
CREATE TABLE IF NOT EXISTS users(
  username TEXT PRIMARY KEY,
  display_name TEXT,
  email TEXT,
  created_at TEXT NOT NULL,
  last_seen TEXT,
  onboarded INTEGER NOT NULL DEFAULT 0,
  settings TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS user_subjects(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  subject TEXT NOT NULL,
  level TEXT NOT NULL,
  current_grade INTEGER NOT NULL,
  target_grade INTEGER NOT NULL,
  textbook_id INTEGER,
  textbook_other TEXT,
  exam_date TEXT,
  position INTEGER NOT NULL DEFAULT 0,
  UNIQUE(username, subject)
);
CREATE TABLE IF NOT EXISTS topic_state(
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  subject TEXT NOT NULL,
  topic_code TEXT NOT NULL,
  enabled INTEGER,
  confidence INTEGER,
  custom_name TEXT,
  PRIMARY KEY(username, subject, topic_code)
);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  subject TEXT,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  detail TEXT,
  topic_code TEXT,
  date TEXT NOT NULL,
  minutes INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'todo',
  pinned INTEGER NOT NULL DEFAULT 0,
  origin TEXT NOT NULL DEFAULT 'auto',
  meta TEXT NOT NULL DEFAULT '{}',
  sort INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  done_at TEXT
);
CREATE INDEX IF NOT EXISTS tasks_user_date ON tasks(username, date);
CREATE TABLE IF NOT EXISTS day_overrides(
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  date TEXT NOT NULL,
  minutes INTEGER NOT NULL,
  note TEXT,
  PRIMARY KEY(username, date)
);
CREATE TABLE IF NOT EXISTS dismissed_issues(
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  key TEXT NOT NULL,
  dismissed_at TEXT NOT NULL,
  PRIMARY KEY(username, key)
);
CREATE TABLE IF NOT EXISTS grade_log(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  subject TEXT NOT NULL,
  date TEXT NOT NULL,
  grade INTEGER NOT NULL,
  note TEXT
);
CREATE TABLE IF NOT EXISTS paper_attempts(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  resource_id INTEGER NOT NULL,
  date TEXT NOT NULL,
  score REAL,
  max_score REAL,
  note TEXT
);
CREATE INDEX IF NOT EXISTS attempts_user ON paper_attempts(username, resource_id);
CREATE TABLE IF NOT EXISTS resource_marks(
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  resource_id INTEGER NOT NULL,
  status TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(username, resource_id)
);

-- ── coach & feedback ──
CREATE TABLE IF NOT EXISTS chats(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  title TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages(
  id INTEGER PRIMARY KEY,
  chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  sources TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback_jobs(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  rubric TEXT NOT NULL,
  subject TEXT,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  words INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  progress TEXT,
  result TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE TABLE IF NOT EXISTS usage_log(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL,
  action TEXT NOT NULL,
  ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS usage_user ON usage_log(username, action, ts);

-- ── language subjects: the works a student studies (see works.py) ──
CREATE TABLE IF NOT EXISTS works(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  subject TEXT NOT NULL,
  title TEXT NOT NULL,
  author TEXT,
  kind TEXT NOT NULL DEFAULT 'other',
  part TEXT NOT NULL DEFAULT 'undecided',
  notes TEXT,
  file_name TEXT,
  file_ext TEXT,
  file_size INTEGER,
  stored_name TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS works_user ON works(username, subject);

-- ── key dates: school tests, coursework deadlines, final exam papers (see planner.event_drafts) ──
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  date TEXT NOT NULL,
  kind TEXT NOT NULL,              -- test | deadline | exam | event
  subject TEXT,                    -- NULL: core (TOK, EE, CAS) or general
  title TEXT NOT NULL,
  note TEXT,
  prep_minutes INTEGER NOT NULL DEFAULT 0,  -- study time to schedule before it (0 = just show it)
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_user_date ON events(username, date);

-- ── school key dates shared by every account (see app/keydates.py); copied into `events` per student ──
CREATE TABLE IF NOT EXISTS key_dates(
  id TEXT PRIMARY KEY,
  date TEXT NOT NULL,
  kind TEXT NOT NULL,
  subjects TEXT,                   -- JSON list of catalogue keys, NULL = every student
  levels TEXT,                     -- JSON list, NULL = both levels
  title TEXT NOT NULL,
  note TEXT,
  prep_minutes INTEGER NOT NULL DEFAULT 0,
  topics TEXT,                     -- JSON {subject key: [topic codes]}
  src TEXT
);
CREATE TABLE IF NOT EXISTS core_dismissed(
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  core_id TEXT NOT NULL,
  PRIMARY KEY(username, core_id)
);
-- ── admin tools (see app/admin*.py) ──
-- Changes an admin made to the school key dates in app/key_dates*.py: custom=1 rows are dates added in the app (fields = the whole date),
-- other rows change or delete a built-in date. keydates.load_core applies these on top of the files at every start-up.
CREATE TABLE IF NOT EXISTS key_date_edits(
  id TEXT PRIMARY KEY,
  custom INTEGER NOT NULL DEFAULT 0,
  deleted INTEGER NOT NULL DEFAULT 0,
  fields TEXT NOT NULL DEFAULT '{}'
);
-- Library corrections that survive re-scans, keyed by the file's path on the drive.
CREATE TABLE IF NOT EXISTS resource_overrides(
  path TEXT PRIMARY KEY,
  subject TEXT, level TEXT, topic_code TEXT, kind TEXT,
  hidden INTEGER NOT NULL DEFAULT 0,
  note TEXT
);
-- The textbook the class uses for a subject and level (shown first, and chosen for new students).
CREATE TABLE IF NOT EXISTS class_books(
  subject TEXT NOT NULL, level TEXT NOT NULL, path TEXT NOT NULL,
  PRIMARY KEY(subject, level)
);
CREATE TABLE IF NOT EXISTS admin_log(
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL, admin TEXT NOT NULL, action TEXT NOT NULL, detail TEXT
);

-- ── question bank (student data only; the questions live in qbank.db and are keyed here by their stable `uid`) ──
CREATE TABLE IF NOT EXISTS qb_attempts(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  uid TEXT NOT NULL,
  score INTEGER NOT NULL,
  max INTEGER NOT NULL,
  seconds INTEGER,
  mode TEXT NOT NULL DEFAULT 'practice',
  paper_id INTEGER,
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS qb_att_user ON qb_attempts(username, uid);
CREATE INDEX IF NOT EXISTS qb_att_paper ON qb_attempts(paper_id);
CREATE TABLE IF NOT EXISTS qb_flags(
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  uid TEXT NOT NULL,
  PRIMARY KEY(username, uid)
);
CREATE TABLE IF NOT EXISTS qb_papers(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  created TEXT NOT NULL,
  title TEXT NOT NULL,
  spec TEXT NOT NULL DEFAULT '{}',
  items TEXT NOT NULL DEFAULT '{}',
  total_marks INTEGER NOT NULL DEFAULT 0,
  minutes INTEGER,
  result TEXT
);
CREATE INDEX IF NOT EXISTS qb_papers_user ON qb_papers(username, id);

"""

_init_lock = threading.Lock()
_initialised = False


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(config.DB_PATH, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA temp_store=MEMORY")
    return con


def init() -> None:
    global _initialised
    with _init_lock:
        if _initialised:
            return
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        con = connect()
        try:
            con.execute("PRAGMA journal_mode=WAL")
            row = None
            try:
                row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            except sqlite3.OperationalError:
                pass
            if row and int(row[0]) != SCHEMA_VERSION:
                # The library index is derived data: rebuild it rather than migrate. User tables are kept.
                for t in ("chunks", "res_fts", "resources"):
                    con.execute(f"DROP TABLE IF EXISTS {t}")
            con.executescript(SCHEMA)
            cols = {r[1] for r in con.execute("PRAGMA table_info(topic_state)")}
            if "coverage" not in cols:  # 0 not started .. 4 secure (see planner.COVERAGE)
                con.execute("ALTER TABLE topic_state ADD COLUMN coverage INTEGER NOT NULL DEFAULT 0")
            cols = {r[1] for r in con.execute("PRAGMA table_info(events)")}
            for name in ("core_id", "core_state", "topics"):  # core_id NULL = the student's own date; core_state synced | edited; topics = JSON list of topic codes
                if name not in cols:
                    con.execute(f"ALTER TABLE events ADD COLUMN {name} TEXT")
            con.execute("CREATE INDEX IF NOT EXISTS events_core ON events(username, core_id)")
            con.execute("INSERT INTO meta(key,value) VALUES('schema_version',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(SCHEMA_VERSION),))
        finally:
            con.close()
        _initialised = True


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    """A write transaction. Commits on success, rolls back on error."""
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


@contextmanager
def ro() -> Iterator[sqlite3.Connection]:
    con = connect()
    try:
        yield con
    finally:
        con.close()


def rows(con: sqlite3.Connection, sql: str, params: tuple | list = ()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, params).fetchall()]


def one(con: sqlite3.Connection, sql: str, params: tuple | list = ()) -> dict | None:
    r = con.execute(sql, params).fetchone()
    return dict(r) if r else None


def get_meta(con: sqlite3.Connection, key: str, default: Any = None) -> Any:
    r = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    if not r:
        return default
    try:
        return json.loads(r[0])
    except (ValueError, TypeError):
        return r[0]


def set_meta(con: sqlite3.Connection, key: str, value: Any) -> None:
    con.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))
