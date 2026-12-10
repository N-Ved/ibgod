"""Admin tools: ops (backups, library scan, recent errors, admin activity). Routes live under /api/admin (see app/admin.py)."""
from __future__ import annotations

import logging
import time
from collections import deque
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from . import backup, config, db, indexer
from .admin_common import admin_only, log_action
from .auth import User

router = APIRouter()


class _Ring(logging.Handler):
    """Keeps the last 50 ERROR records for the admin page: time, logger and message only (no stack traces, nothing from request bodies)."""

    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.items: deque = deque(maxlen=50)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.items.append({"at": datetime.fromtimestamp(record.created).isoformat(timespec="seconds"), "logger": record.name, "message": record.getMessage()[:300]})
        except Exception:
            pass


_ring = next((h for h in logging.getLogger().handlers if isinstance(h, _Ring)), None) or _Ring()
if _ring not in logging.getLogger().handlers:
    logging.getLogger().addHandler(_ring)


@router.get("/ops")
def ops():
    backups = backup.list_backups()
    with db.ro() as con:
        last_scan = db.get_meta(con, "last_scan", None)
        actions = db.rows(con, "SELECT id, at, admin, action, detail FROM admin_log ORDER BY id DESC LIMIT 50")
    newest = max((b["modified"] for b in backups), default=None)
    return {"backups": backups, "latest_backup_age_s": int(time.time() - newest) if newest else None, "backup_thread": backup.is_running(), "background_jobs": config.BACKGROUND_JOBS,
            "index": indexer.status(), "last_scan": last_scan, "actions": actions, "errors": list(reversed(_ring.items))}


@router.post("/ops/backup")
def run_backup(user: User = Depends(admin_only)):
    path = backup.run_once()
    with db.tx() as con:
        log_action(con, user.username, "ops.backup", {"name": path.rsplit("/", 1)[-1] if path else None})
    return {"name": path.rsplit("/", 1)[-1] if path else None, "message": None if path else "Nothing to back up yet: no student has signed in."}


@router.get("/ops/backups/{name}")
def download_backup(name: str, user: User = Depends(admin_only)):
    folder = (config.DATA_DIR / "backups").resolve()
    full = (folder / name).resolve()
    if not backup.NAME_RE.fullmatch(name) or full.parent != folder:
        raise HTTPException(400, "Not a backup file name")
    if not full.is_file():
        raise HTTPException(404, "Backup not found")
    with db.tx() as con:  # the file holds every student's data
        log_action(con, user.username, "ops.backup_download", {"name": name})
    return FileResponse(full, media_type="application/octet-stream", filename=name, content_disposition_type="attachment", headers={"Cache-Control": "no-store"})


@router.post("/ops/rescan")
def rescan(user: User = Depends(admin_only)):
    from . import main  # late import: main imports this module
    main.admin_rescan(user)
    with db.tx() as con:
        log_action(con, user.username, "ops.rescan")
    return {"ok": True}
