"""What time it is for the person using the app.

The browser sends its time zone in the `ibgod_tz` cookie (web/js/core.js), so "today" is the date on the student's own
device, wherever they are. Plan dates are plain calendar dates and never move when the time zone changes. Work with no
device behind it (start-up, backups) uses the server's clock; the command line uses the student's last known time zone.

Question-bank timestamps stay on the server's clock, because spaced review measures the time between them. `show`
converts them for display.
"""
from __future__ import annotations

import re
import sqlite3
from contextvars import ContextVar
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import db

COOKIE = "ibgod_tz"
_NAME = re.compile(r"[A-Za-z0-9_+-]{1,32}(?:/[A-Za-z0-9_+-]{1,32}){0,2}")
_zone: ContextVar[ZoneInfo | None] = ContextVar("ibgod_zone", default=None)
_saved: dict[str, str] = {}  # username -> zone name already in the database


def _parse(name: str | None) -> ZoneInfo | None:
    if not name or not _NAME.fullmatch(name):
        return None
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):  # not a time zone this server knows
        return None


def use(name: str | None) -> None:
    """Use this time zone for the rest of the request; an unknown or missing one means the server's clock."""
    _zone.set(_parse(name))


def now() -> datetime:
    """The local time, without an offset (that is how the app stores times)."""
    return datetime.now(_zone.get()).replace(tzinfo=None)


def today() -> date:
    return now().date()


def show(stamp: str | None) -> str | None:
    """A stored server-clock time as the local time of the person looking at it."""
    zone = _zone.get()
    if not stamp or not zone:
        return stamp
    return datetime.fromisoformat(stamp).astimezone(zone).replace(tzinfo=None).isoformat(timespec="seconds")


def remember(username: str) -> None:
    """Keep the student's time zone for work done without their device."""
    zone = _zone.get()
    if zone and _saved.get(username) != zone.key:
        with db.tx() as con:
            db.set_meta(con, f"tz:{username}", zone.key)
        _saved[username] = zone.key


def use_last_known(con: sqlite3.Connection, username: str) -> None:
    use(db.get_meta(con, f"tz:{username}"))


def forget(con: sqlite3.Connection, username: str) -> None:
    con.execute("DELETE FROM meta WHERE key=?", (f"tz:{username}",))
    _saved.pop(username, None)
