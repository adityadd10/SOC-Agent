"""Requires the live M8 infra stack (specifically Postgres) — belongs in
tests/integration/, not beside platform_core's unit tests, per
docs/architecture/02-folder-structure.md §5.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from soc_platform.platform_core.app import create_app


@pytest.mark.asyncio
async def test_health_reports_ok_and_real_db_connectivity() -> None:
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body == {"status": "ok", "database": "connected"}


@pytest.mark.asyncio
async def test_metrics_stub_reachable_without_auth() -> None:
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/metrics")

    assert response.status_code == 200
    assert response.json()["status"] == "stub"
