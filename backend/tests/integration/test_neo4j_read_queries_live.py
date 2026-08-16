"""Requires the live M8 infra stack (Neo4j) — belongs in
tests/integration/, not beside knowledge's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

The three read queries this module implements
(`Neo4jGraphStore.blast_radius`/`campaign_by_observable`/
`structural_similarity`) all traverse through `Incident` nodes — and no
`Incident` node exists in the real pipeline until Phase 7's agents create
the first one (`knowledge/README.md`'s "Incident nodes: deliberately
absent" section, M22). So these tests build the *minimal* synthetic
`Incident`/`INVOLVES_*`/`MAPPED_TO` fixture each query needs, directly via
raw Cypher — proving the query *logic* is correct now, honestly separate
from proving it against real production data (once real incidents exist to
test against).

**A real bug found while validating Module M24, not this module** (fixed
here since this is where it lives): `test_campaign_by_observable_...`
originally derived its per-run IP from `hash(marker) % 250` — only 250
possible values, `MERGE`d onto a shared `Observable` node keyed by `value`
that persists in the live dev Neo4j instance across every suite run. After
enough repeated runs (this session rebuilt/retested this suite many times
across M24's own validation), two different runs' markers collided on the
same IP, so `campaign_by_observable` correctly found *two* incidents
against the same observable — a false test failure, not a real regression.
Fixed the same way M17's `dedup_key`-collision bug was: widen the id space
so the collision this test actually exercises can't be a same-value
collision, not by asserting around it.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

import pytest

from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_blast_radius_finds_a_user_reachable_from_an_asset_via_incident() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    asset_id = f"test-asset-{marker}"
    user_id = f"test-user-{marker}"
    incident_id = f"test-incident-{marker}"

    store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        async with store._driver.session() as session:  # noqa: SLF001 — test-only fixture setup
            await session.run(
                """
                MERGE (a:Asset {asset_id: $assetId})
                MERGE (u:User {user_id: $userId})
                MERGE (i:Incident {incident_id: $incidentId})
                MERGE (i)-[:INVOLVES_ASSET]->(a)
                MERGE (i)-[:INVOLVES_USER]->(u)
                """,
                assetId=asset_id,
                userId=user_id,
                incidentId=incident_id,
            )

        result = await store.blast_radius(asset_id)
    finally:
        await store.close()

    assert any(node.label == "User" and node.key == user_id for node in result)


@pytest.mark.asyncio
async def test_campaign_by_observable_finds_the_incident_that_involves_it() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    # 250*250 = 62500 possible values (vs. the single-octet 250 this
    # replaced) — collisions against leftover Observable nodes from earlier
    # suite runs are now negligible. hashlib, not the builtin `hash()`,
    # since string hash() is randomized per-process and was never actually
    # the problem — the single-octet space was.
    digest = hashlib.sha256(marker.encode()).digest()
    ip = f"203.0.{digest[0] % 250 + 1}.{digest[1] % 250 + 1}"
    incident_id = f"test-incident-{marker}"

    store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        async with store._driver.session() as session:  # noqa: SLF001
            await session.run(
                """
                MERGE (o:Observable {value: $ip, type: 'ip'})
                MERGE (i:Incident {incident_id: $incidentId})
                SET i.risk_score = 75.0, i.created_at = datetime($createdAt)
                MERGE (i)-[:INVOLVES_OBSERVABLE]->(o)
                """,
                ip=ip,
                incidentId=incident_id,
                createdAt=datetime.now(UTC).isoformat(),
            )

        result = await store.campaign_by_observable("ip", ip)
    finally:
        await store.close()

    assert len(result) == 1
    assert result[0].incident_id == incident_id
    assert result[0].risk_score == 75.0


@pytest.mark.asyncio
async def test_structural_similarity_finds_incidents_sharing_a_technique() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    incident_a = f"test-incident-a-{marker}"
    incident_b = f"test-incident-b-{marker}"
    technique_id = f"T9{abs(hash(marker)) % 900 + 100}"

    store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        async with store._driver.session() as session:  # noqa: SLF001
            await session.run(
                """
                MERGE (t:Technique {technique_id: $techniqueId})
                MERGE (a:Incident {incident_id: $incidentA})
                MERGE (b:Incident {incident_id: $incidentB})
                MERGE (a)-[:MAPPED_TO]->(t)
                MERGE (b)-[:MAPPED_TO]->(t)
                """,
                techniqueId=technique_id,
                incidentA=incident_a,
                incidentB=incident_b,
            )

        result = await store.structural_similarity(incident_a)
    finally:
        await store.close()

    assert len(result) == 1
    assert result[0].incident_id == incident_b
    assert technique_id in result[0].shared_techniques
    assert result[0].overlap_count == 1


@pytest.mark.asyncio
async def test_blast_radius_against_a_real_asset_with_no_incidents_is_empty() -> None:
    """The honest, current-state answer for a real M18 seed asset: no
    Incident exists yet, so no blast radius exists yet either — `[]`, not
    an error.
    """
    settings = get_settings()
    store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        result = await store.blast_radius("prod-db-01.corp.local")
    finally:
        await store.close()

    assert result == ()
