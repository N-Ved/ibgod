"""Shared pieces for the admin tools: the admin-only dependency and the action log."""
from __future__ import annotations

import json
from datetime import datetime

from fastapi import Depends, HTTPException

from .auth import User, current_user


def admin_only(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Admins only")
    return user


def log_action(con, admin: str, action: str, detail: dict | str | None = None) -> None:
    con.execute("INSERT INTO admin_log(at, admin, action, detail) VALUES(?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), admin, action, json.dumps(detail) if isinstance(detail, (dict, list)) else detail))
