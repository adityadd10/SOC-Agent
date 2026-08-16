"""Minimal platform auth for v1 (docs/architecture/01-system-architecture.md §5,
docs/architecture/07-kafka-api-contract.md §3). Every `/api/v1/*` router built
from Module M18 onward depends on `require_api_key`; `/health` and `/metrics` are
the deliberate exceptions — see the docstring below for why. Full IAM/RBAC for
the platform's own admin surface is v2.

Nothing depends on this yet in M9 (there are no `/api/v1/*` routers until later
modules), but the mechanism is real and ready rather than invented ad hoc by
whichever module happens to add the first protected route.
"""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status

from soc_platform.platform_core.config import Settings, get_settings


async def require_api_key(
    x_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    """Refines docs/architecture/07-kafka-api-contract.md §3's "every endpoint
    except /health" to also exclude /metrics: both are operational endpoints
    (Docker healthchecks, Prometheus scraping) that infrastructure — not an
    authenticated analyst — calls, and neither should need to carry an
    application-level credential to answer "are you alive."
    """
    if x_api_key != settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header",
        )
