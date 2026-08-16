"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside context_engine's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

End-to-end: a real NormalizedEvent, persisted via the real repositories,
enriched by the real `BuildContextUseCase` wired to the real Postgres
repositories (M18-M20) and the real mock TI/GeoIP services (M19) — against
the actual seed data loaded by Module M18/M19's loader
(`interfaces/workers/load_seed_data_main.py`), not fixtures created just for
this test. Requires that seed data to already be loaded (documented in
`data/README.md`); skips cleanly if it isn't.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from soc_platform.context_engine.application.build_context import BuildContextUseCase
from soc_platform.context_engine.infrastructure.geoip_mock import MockGeoIpService
from soc_platform.context_engine.infrastructure.historical_repository import (
    SqlAlchemyHistoricalContextRepository,
)
from soc_platform.context_engine.infrastructure.repository import (
    SqlAlchemyAssetRepository,
    SqlAlchemyUserRepository,
)
from soc_platform.context_engine.infrastructure.threat_intel_mock import MockThreatIntelService
from soc_platform.events.domain.normalized_event import (
    Actor,
    Device,
    EventStatus,
    NormalizedEvent,
    Observable,
    Severity,
)
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.events.infrastructure.repository import (
    SqlAlchemyNormalizedEventRepository,
    SqlAlchemyRawEventRepository,
)
from soc_platform.generator.infrastructure.fixtures import C2_DESTINATIONS
from soc_platform.platform_core.db import async_session_factory

_SEED_ASSET_ID = "prod-db-01.corp.local"  # real M18 seed asset
_SEED_USER_ID = "AIDA1J2ALVAREZ"  # real M18 seed user (j.alvarez)


@pytest.mark.asyncio
async def test_full_ucso_assembled_against_real_seed_data() -> None:
    async with async_session_factory() as session:
        seeded_asset = await SqlAlchemyAssetRepository(session).get(_SEED_ASSET_ID)
        seeded_user = await SqlAlchemyUserRepository(session).get(_SEED_USER_ID)
    if seeded_asset is None or seeded_user is None:
        pytest.skip("M18/M19 seed data not loaded — run load_seed_data_main.py first")

    malicious_ip = C2_DESTINATIONS[0][0]
    raw = RawEvent(source_type=SourceType.AWS_CLOUDTRAIL, raw_payload={"_test": str(uuid.uuid4())})
    event = NormalizedEvent(
        raw_event_id=raw.event_id,
        category="IAM",
        category_uid=3,
        class_name="Authentication",
        class_uid=3002,
        activity_name="logon_failed",
        time=datetime.now(UTC),
        ingested_at=datetime.now(UTC),
        severity=Severity.MEDIUM,
        status=EventStatus.FAILURE,
        message="test",
        actor=Actor(user_id=_SEED_USER_ID, username="j.alvarez"),
        device=Device(hostname=_SEED_ASSET_ID),
        observables=(Observable(type="ip", value=malicious_ip),),
        dedup_key=f"test-build-context-{uuid.uuid4()}",
    )

    async with async_session_factory() as session:
        await SqlAlchemyRawEventRepository(session).save(raw)
        await SqlAlchemyNormalizedEventRepository(session).save(event)

        use_case = BuildContextUseCase(
            asset_repository=SqlAlchemyAssetRepository(session),
            user_repository=SqlAlchemyUserRepository(session),
            threat_intel_service=MockThreatIntelService(),
            geo_ip_service=MockGeoIpService(),
            historical_context_repository=SqlAlchemyHistoricalContextRepository(session),
        )
        ucso = await use_case.build(event)

    assert ucso.asset is not None
    assert ucso.asset.asset_id == _SEED_ASSET_ID
    assert ucso.actor is not None
    assert ucso.actor.username == "j.alvarez"
    assert ucso.threat_intel.known_malicious is True
    assert ucso.preliminary_mitre_candidates == ("T1110", "T1110.001")
    assert ucso.context_metadata.enrichment_completeness.asset is True
    assert ucso.context_metadata.enrichment_completeness.actor is True
