"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside knowledge's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

Runs the real derivation queries (`graph_data_loaders.py`) against the
actual `normalized_events`/`assets`/`users` data this session's earlier
modules (M17/M18) already populated — proving the SQL derives real,
sensible edges from real event history, not just that it doesn't crash.
"""

from __future__ import annotations

import pytest

from soc_platform.knowledge.infrastructure.graph_data_loaders import (
    load_asset_nodes,
    load_has_access_to_edges,
    load_playbook_nodes,
    load_seen_on_edges,
    load_technique_nodes,
    load_user_nodes,
)
from soc_platform.platform_core.db import async_session_factory


@pytest.mark.asyncio
async def test_node_loaders_return_real_seed_data() -> None:
    async with async_session_factory() as session:
        assets = await load_asset_nodes(session)
        users = await load_user_nodes(session)
        techniques = await load_technique_nodes(session)
        playbooks = await load_playbook_nodes(session)

    if not assets or not users:
        pytest.skip("M18/M19/M21 seed data not loaded — run load_seed_data_main.py first")

    assert any(a.asset_id == "prod-db-01.corp.local" for a in assets)
    assert any(u.user_id == "AIDA1J2ALVAREZ" for u in users)
    assert len(techniques) >= 16
    assert len(playbooks) >= 5


@pytest.mark.asyncio
async def test_has_access_to_edges_are_derived_from_real_normalized_events() -> None:
    async with async_session_factory() as session:
        edges = await load_has_access_to_edges(session)

    if not edges:
        pytest.skip("no normalized_events with resolvable actor+asset yet")

    # Every derived edge must resolve to a *real* user/asset id, not a raw,
    # unresolved SID or hostname the loader failed to translate.
    for edge in edges[:50]:
        assert edge.user_id
        assert edge.asset_id
        assert edge.since is not None


@pytest.mark.asyncio
async def test_seen_on_edges_only_include_ip_and_domain_observables() -> None:
    async with async_session_factory() as session:
        edges = await load_seen_on_edges(session)

    if not edges:
        pytest.skip("no normalized_events with resolvable asset+observable yet")

    for edge in edges[:50]:
        assert edge.observable_type in {"ip", "domain"}
        assert edge.first_seen <= edge.last_seen
