"""Admin tools router: every route needs an admin (see admin_common.admin_only)."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from . import admin_dates, admin_library, admin_ops, admin_people
from .admin_common import admin_only

router = APIRouter(prefix="/api/admin", dependencies=[Depends(admin_only)])
for _m in (admin_dates, admin_people, admin_library, admin_ops):
    router.include_router(_m.router)
