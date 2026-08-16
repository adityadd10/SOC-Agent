"""Fixes a real cross-test failure discovered while building Module M17's
live DB integration tests: `platform_core/db.py`'s `engine`/
`async_session_factory` are process-global singletons, and pytest-asyncio's
default (a fresh event loop per test function) means each test runs on a
*different* loop. asyncpg connections are bound to the loop that created
them, so a connection checked back into the pool by test A gets handed to
test B's differently-scoped loop on the next checkout — "cannot perform
operation: another operation is in progress", not a real concurrency bug in
this codebase.

Disposing the pool before every DB-touching integration test forces a fresh
connection under whichever loop is actually running, at the cost of one
extra connect per test — a fine trade in a test suite, and it changes
nothing about how the real (single-event-loop) application behaves.
"""

from __future__ import annotations

import pytest

from soc_platform.platform_core.db import engine


@pytest.fixture(autouse=True)
async def _fresh_engine_pool_per_test() -> None:
    await engine.dispose()
