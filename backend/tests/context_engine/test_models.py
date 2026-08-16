from __future__ import annotations

import pytest

from soc_platform.context_engine.domain.models import (
    ActorContext,
    AssetContext,
    AssetCriticality,
    Environment,
    HistoricalContext,
    NormalLoginHours,
)
from soc_platform.shared_kernel.domain.value_objects import DomainValueError


class TestAssetContext:
    def test_valid_asset_constructs(self) -> None:
        asset = AssetContext(
            asset_id="prod-db-01.corp.local",
            name="Prod DB 01",
            criticality=AssetCriticality.TIER0,
            owner="platform-engineering",
            environment=Environment.PRODUCTION,
            tags=("asset_type:server",),
        )
        assert asset.criticality == AssetCriticality.TIER0

    def test_rejects_empty_asset_id(self) -> None:
        with pytest.raises(DomainValueError):
            AssetContext(
                asset_id="",
                name="x",
                criticality=AssetCriticality.TIER3,
                owner="x",
                environment=Environment.PRODUCTION,
            )

    def test_rejects_empty_name(self) -> None:
        with pytest.raises(DomainValueError):
            AssetContext(
                asset_id="x",
                name="  ",
                criticality=AssetCriticality.TIER3,
                owner="x",
                environment=Environment.PRODUCTION,
            )


class TestNormalLoginHours:
    def test_valid_hours_construct(self) -> None:
        hours = NormalLoginHours(start_hour_utc=8, end_hour_utc=18)
        assert hours.timezone == "UTC"

    @pytest.mark.parametrize("start,end", [(-1, 18), (8, 24), (25, 26)])
    def test_rejects_out_of_range_hours(self, start: int, end: int) -> None:
        with pytest.raises(DomainValueError):
            NormalLoginHours(start_hour_utc=start, end_hour_utc=end)


class TestActorContext:
    def test_valid_actor_constructs(self) -> None:
        actor = ActorContext(
            user_id="AIDA1J2ALVAREZ",
            username="j.alvarez",
            department="Finance",
            is_privileged=False,
            normal_locations=("us-east-1",),
            normal_login_hours=NormalLoginHours(8, 18),
        )
        assert actor.username == "j.alvarez"

    def test_rejects_empty_user_id(self) -> None:
        with pytest.raises(DomainValueError):
            ActorContext(user_id="", username="x", department="x", is_privileged=False)

    def test_rejects_empty_username(self) -> None:
        with pytest.raises(DomainValueError):
            ActorContext(user_id="x", username="", department="x", is_privileged=False)


class TestHistoricalContext:
    def test_defaults_to_empty_incident_fields(self) -> None:
        context = HistoricalContext(similar_event_count_24h=3)
        assert context.related_incident_ids == ()
        assert context.related_alert_ids == ()

    def test_rejects_negative_count(self) -> None:
        with pytest.raises(DomainValueError):
            HistoricalContext(similar_event_count_24h=-1)
