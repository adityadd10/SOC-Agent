"""Unit tests for SyncGraphUseCase — pure orchestration, exercised with a
fake (tests/knowledge/graph_fakes.py), no live Neo4j required.
"""

from __future__ import annotations

from datetime import UTC, datetime

from soc_platform.knowledge.application.sync_graph import SyncGraphUseCase
from soc_platform.knowledge.domain.graph_models import (
    AssetNode,
    HasAccessToEdge,
    PlaybookNode,
    SeenOnEdge,
    TechniqueNode,
    UserNode,
)
from tests.knowledge.graph_fakes import FakeGraphStore


def _empty_sync_kwargs() -> dict:
    return dict(
        assets=(),
        users=(),
        techniques=(),
        playbooks=(),
        has_access_to_edges=(),
        seen_on_edges=(),
    )


class TestSyncGraphUseCase:
    async def test_ensures_constraints_before_anything_else(self) -> None:
        store = FakeGraphStore()
        use_case = SyncGraphUseCase(store)

        await use_case.sync(**_empty_sync_kwargs())

        assert store.call_order[0] == "ensure_constraints"

    async def test_nodes_are_upserted_before_edges(self) -> None:
        store = FakeGraphStore()
        use_case = SyncGraphUseCase(store)
        asset = AssetNode(asset_id="a1", criticality="tier1", environment="production")
        user = UserNode(user_id="u1", is_privileged=False, department="Engineering")
        edge = HasAccessToEdge(user_id="u1", asset_id="a1", since=datetime.now(UTC))

        await use_case.sync(
            assets=(asset,),
            users=(user,),
            techniques=(),
            playbooks=(),
            has_access_to_edges=(edge,),
            seen_on_edges=(),
        )

        node_calls = {"upsert_assets", "upsert_users", "upsert_techniques", "upsert_playbooks"}
        edge_calls = {"upsert_has_access_to", "upsert_seen_on"}
        node_indices = [store.call_order.index(c) for c in node_calls if c in store.call_order]
        edge_indices = [store.call_order.index(c) for c in edge_calls if c in store.call_order]
        assert max(node_indices) < min(edge_indices)

    async def test_passes_every_batch_through_unchanged(self) -> None:
        store = FakeGraphStore()
        use_case = SyncGraphUseCase(store)
        asset = AssetNode(asset_id="a1", criticality="tier0", environment="production")
        technique = TechniqueNode(
            technique_id="T1078", name="Valid Accounts", tactics=("Persistence",)
        )
        playbook = PlaybookNode(playbook_id="p1", title="Test Playbook")
        seen_on = SeenOnEdge(
            observable_type="ip",
            observable_value="1.2.3.4",
            asset_id="a1",
            first_seen=datetime.now(UTC),
            last_seen=datetime.now(UTC),
        )

        await use_case.sync(
            assets=(asset,),
            users=(),
            techniques=(technique,),
            playbooks=(playbook,),
            has_access_to_edges=(),
            seen_on_edges=(seen_on,),
        )

        assert store.assets == (asset,)
        assert store.techniques == (technique,)
        assert store.playbooks == (playbook,)
        assert store.seen_on_edges == (seen_on,)

    async def test_result_counts_match_input_batch_sizes(self) -> None:
        store = FakeGraphStore()
        use_case = SyncGraphUseCase(store)
        assets = tuple(
            AssetNode(asset_id=f"a{i}", criticality="tier2", environment="staging")
            for i in range(3)
        )

        result = await use_case.sync(**{**_empty_sync_kwargs(), "assets": assets})

        assert result.assets == 3
        assert result.users == 0
        assert result.has_access_to_edges == 0
