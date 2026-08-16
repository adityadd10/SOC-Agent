"""Health/metrics router (docs/architecture/07-kafka-api-contract.md §4). The only
router that exists after M9 — every other router in the endpoint outline is added
by the module that implements what it serves.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.platform_core.db import get_db_session

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check(session: AsyncSession = Depends(get_db_session)) -> dict:
    """Liveness + real DB connectivity check — not just "the process is running."
    Not behind `require_api_key`: Docker healthchecks and load balancers need to
    reach this unauthenticated (docs/architecture/07-kafka-api-contract.md §4).
    """
    await session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@router.get("/metrics")
async def metrics() -> dict:
    """Prometheus-exposition-format stub. Full dashboards are a v2 decision
    (docs/architecture/01-system-architecture.md §5) — this endpoint exists now
    so that's a real seam, not something retrofitted later.
    """
    return {"status": "stub", "note": "Prometheus exposition format lands in v2"}
