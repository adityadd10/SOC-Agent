"""Guards the whole point of deriving seed data from
`generator/infrastructure/fixtures.py` instead of hand-typing a second,
independent list: if the two ever silently drift apart, a real generated
event's `actor.user_id`/`device.hostname`/`actor.account_id` would stop
resolving against the asset/user directory, and the Context Engine would
start quietly enriching nothing. These tests fail loudly instead.
"""

from __future__ import annotations

from soc_platform.context_engine.domain.models import AssetCriticality, Environment
from soc_platform.generator.infrastructure.fixtures import (
    AWS_ACCOUNTS,
    AZURE_SUBSCRIPTIONS,
    GCP_PROJECTS,
    IDENTITY_POOL,
    SERVERS,
    hostname_for,
)
from soc_platform.interfaces.workers.generate_seed_data_main import build_assets, build_users


class TestBuildUsers:
    def test_one_user_per_identity_in_the_pool(self) -> None:
        users = build_users()
        assert len(users) == len(IDENTITY_POOL)

    def test_every_identity_user_id_is_present(self) -> None:
        users = build_users()
        user_ids = {u["id"] for u in users}
        assert user_ids == {identity.user_id for identity in IDENTITY_POOL}

    def test_privileged_flag_and_department_carried_through(self) -> None:
        users = build_users()
        by_id = {u["id"]: u for u in users}
        for identity in IDENTITY_POOL:
            record = by_id[identity.user_id]
            assert record["username"] == identity.username
            assert record["department"] == identity.department
            assert record["is_privileged"] == identity.is_privileged
            assert record["normal_locations"] == [identity.home_region]

    def test_normal_login_hours_are_valid_and_consistent(self) -> None:
        for user in build_users():
            hours = user["normal_login_hours"]
            assert 0 <= hours["start_hour_utc"] < hours["end_hour_utc"] <= 24


class TestBuildAssets:
    def test_asset_ids_are_unique(self) -> None:
        assets = build_assets()
        ids = [a["id"] for a in assets]
        assert len(ids) == len(set(ids))

    def test_every_cloud_account_is_represented(self) -> None:
        assets = build_assets()
        ids = {a["id"] for a in assets}
        for account_id, _ in AWS_ACCOUNTS:
            assert account_id in ids
        for subscription_id, _ in AZURE_SUBSCRIPTIONS:
            assert subscription_id in ids
        for project_id, _ in GCP_PROJECTS:
            assert project_id in ids

    def test_every_server_is_represented(self) -> None:
        ids = {a["id"] for a in build_assets()}
        for server in SERVERS:
            assert server in ids

    def test_every_identity_has_a_workstation_matching_hostname_for(self) -> None:
        ids = {a["id"] for a in build_assets()}
        for identity in IDENTITY_POOL:
            assert hostname_for(identity) in ids

    def test_every_asset_has_a_valid_criticality_and_environment(self) -> None:
        valid_criticalities = {c.value for c in AssetCriticality}
        valid_environments = {e.value for e in Environment}
        for asset in build_assets():
            assert asset["criticality"] in valid_criticalities
            assert asset["environment"] in valid_environments

    def test_privileged_identities_get_a_higher_tier_workstation(self) -> None:
        by_id = {a["id"]: a for a in build_assets()}
        for identity in IDENTITY_POOL:
            workstation = by_id[hostname_for(identity)]
            expected = "tier2" if identity.is_privileged else "tier3"
            assert workstation["criticality"] == expected
