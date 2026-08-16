"""Unit tests for BuildContextUseCase — pure orchestration, exercised with
fakes (tests/context_engine/fakes.py), no live Postgres required.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from soc_platform.context_engine.application.build_context import BuildContextUseCase
from soc_platform.context_engine.domain.models import (
    ActorContext,
    AssetContext,
    AssetCriticality,
    Environment,
)
from soc_platform.events.domain.normalized_event import (
    Actor,
    Device,
    EventStatus,
    NormalizedEvent,
    Observable,
    Severity,
)
from tests.context_engine.fakes import (
    FakeAssetRepository,
    FakeGeoIpService,
    FakeHistoricalContextRepository,
    FakeThreatIntelService,
    FakeUserRepository,
)


def _event(**overrides) -> NormalizedEvent:
    defaults = dict(
        raw_event_id=uuid.uuid4(),
        category="Identity & Access Management",
        category_uid=3,
        class_name="Authentication",
        class_uid=3002,
        activity_name="console_login",
        time=datetime.now(UTC),
        ingested_at=datetime.now(UTC),
        severity=Severity.INFORMATIONAL,
        status=EventStatus.SUCCESS,
        message="test event",
    )
    defaults.update(overrides)
    return NormalizedEvent(**defaults)


def _use_case(
    assets=None, users=None, malicious=None, anomalous_ips=None, similar_count=0
) -> BuildContextUseCase:
    return BuildContextUseCase(
        asset_repository=FakeAssetRepository(assets),
        user_repository=FakeUserRepository(users),
        threat_intel_service=FakeThreatIntelService(malicious),
        geo_ip_service=FakeGeoIpService(anomalous_ips),
        historical_context_repository=FakeHistoricalContextRepository(similar_count),
    )


_ASSET = AssetContext(
    asset_id="prod-db-01.corp.local",
    name="Prod DB 01",
    criticality=AssetCriticality.TIER0,
    owner="platform-engineering",
    environment=Environment.PRODUCTION,
)
_ACTOR = ActorContext(
    user_id="AIDA1J2ALVAREZ",
    username="j.alvarez",
    department="Finance",
    is_privileged=False,
    normal_locations=("us-east-1",),
)


class TestAssetResolution:
    async def test_resolves_via_device_hostname(self) -> None:
        use_case = _use_case(assets={"prod-db-01.corp.local": _ASSET})
        event = _event(device=Device(hostname="prod-db-01.corp.local"))

        ucso = await use_case.build(event)

        assert ucso.asset is _ASSET

    async def test_resolves_via_actor_account_id_when_no_device(self) -> None:
        use_case = _use_case(assets={"111122223333": _ASSET})
        event = _event(actor=Actor(account_id="111122223333"))

        ucso = await use_case.build(event)

        assert ucso.asset is _ASSET

    async def test_none_when_nothing_to_look_up(self) -> None:
        use_case = _use_case()
        ucso = await use_case.build(_event())
        assert ucso.asset is None


class TestActorResolution:
    async def test_resolves_via_user_id_first(self) -> None:
        use_case = _use_case(users={"AIDA1J2ALVAREZ": _ACTOR})
        event = _event(actor=Actor(user_id="AIDA1J2ALVAREZ", username="j.alvarez"))

        ucso = await use_case.build(event)

        assert ucso.actor is _ACTOR

    async def test_falls_back_to_username_when_user_id_format_does_not_match(self) -> None:
        # e.g. a Windows SID as user_id — not in the directory's id space at
        # all (context_engine/README.md's "two identity spaces" note).
        use_case = _use_case(users={"AIDA1J2ALVAREZ": _ACTOR})
        event = _event(actor=Actor(user_id="S-1-5-21-...-1004", username="j.alvarez"))

        ucso = await use_case.build(event)

        assert ucso.actor is _ACTOR

    async def test_none_when_unresolvable(self) -> None:
        use_case = _use_case()
        ucso = await use_case.build(_event(actor=Actor(username="nobody")))
        assert ucso.actor is None


class TestThreatIntelIndicatorSelection:
    async def test_prefers_source_ip_over_observables(self) -> None:
        service = FakeThreatIntelService()
        use_case = BuildContextUseCase(
            FakeAssetRepository(),
            FakeUserRepository(),
            service,
            FakeGeoIpService(),
            FakeHistoricalContextRepository(),
        )
        event = _event(
            actor=Actor(source_ip="1.2.3.4"),
            observables=(Observable(type="domain", value="evil.example"),),
        )

        await use_case.build(event)

        assert service.looked_up == ["1.2.3.4"]

    async def test_falls_back_to_first_ip_or_domain_observable(self) -> None:
        service = FakeThreatIntelService()
        use_case = BuildContextUseCase(
            FakeAssetRepository(),
            FakeUserRepository(),
            service,
            FakeGeoIpService(),
            FakeHistoricalContextRepository(),
        )
        event = _event(observables=(Observable(type="domain", value="evil.example"),))

        await use_case.build(event)

        assert service.looked_up == ["evil.example"]

    async def test_no_indicator_skips_the_service_entirely(self) -> None:
        service = FakeThreatIntelService()
        use_case = BuildContextUseCase(
            FakeAssetRepository(),
            FakeUserRepository(),
            service,
            FakeGeoIpService(),
            FakeHistoricalContextRepository(),
        )

        ucso = await use_case.build(_event())

        assert service.looked_up == []
        assert ucso.threat_intel.ip_reputation.value == "unknown"


class TestGeoResolution:
    async def test_resolved_when_source_ip_present(self) -> None:
        use_case = _use_case(users={"u1": _ACTOR}, anomalous_ips={"9.9.9.9"})
        event = _event(actor=Actor(user_id="u1", source_ip="9.9.9.9"))

        ucso = await use_case.build(event)

        assert ucso.geo is not None
        assert ucso.geo.is_anomalous_location is True

    async def test_none_when_no_source_ip(self) -> None:
        use_case = _use_case()
        ucso = await use_case.build(_event())
        assert ucso.geo is None


class TestEnrichmentCompleteness:
    async def test_fully_enriched_event(self) -> None:
        use_case = _use_case(
            assets={"prod-db-01.corp.local": _ASSET},
            users={"u1": _ACTOR},
        )
        event = _event(
            device=Device(hostname="prod-db-01.corp.local"),
            actor=Actor(user_id="u1", source_ip="9.9.9.9"),
        )

        ucso = await use_case.build(event)
        completeness = ucso.context_metadata.enrichment_completeness

        assert completeness.asset is True
        assert completeness.actor is True
        assert completeness.threat_intel is True
        assert completeness.geo is True
        assert completeness.historical is True

    async def test_sparse_event_reports_incomplete_without_erroring(self) -> None:
        use_case = _use_case()
        ucso = await use_case.build(_event())
        completeness = ucso.context_metadata.enrichment_completeness

        assert completeness.asset is False
        assert completeness.actor is False
        assert completeness.threat_intel is False
        assert completeness.geo is False
        assert completeness.historical is True  # the query always runs


class TestPreliminaryMitreCandidates:
    async def test_derived_from_the_event_signature(self) -> None:
        use_case = _use_case()
        event = _event(class_name="Authentication", activity_name="logon_failed")

        ucso = await use_case.build(event)

        assert ucso.preliminary_mitre_candidates == ("T1110", "T1110.001")


class TestUcsoToDict:
    async def test_round_trips_to_a_json_serializable_shape(self) -> None:
        import json

        use_case = _use_case(assets={"prod-db-01.corp.local": _ASSET}, users={"u1": _ACTOR})
        event = _event(
            device=Device(hostname="prod-db-01.corp.local"),
            actor=Actor(user_id="u1", source_ip="9.9.9.9"),
        )

        ucso = await use_case.build(event)
        d = ucso.to_dict()
        json.dumps(d)  # must not raise

        assert d["asset"]["asset_id"] == "prod-db-01.corp.local"
        assert d["actor"]["username"] == "j.alvarez"
        assert d["context_metadata"]["enrichment_completeness"]["asset"] is True
