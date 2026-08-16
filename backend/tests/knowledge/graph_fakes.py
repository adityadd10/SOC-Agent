"""Test double implementing `GraphStore` (domain/graph_ports.py) — what
makes `SyncGraphUseCase`/`MemoryManagerService` testable without a live
Neo4j.
"""

from __future__ import annotations

from soc_platform.knowledge.domain.graph_models import (
    AssetNode,
    HasAccessToEdge,
    PlaybookNode,
    SeenOnEdge,
    TechniqueNode,
    UserNode,
)
from soc_platform.knowledge.domain.retrieval_models import (
    BlastRadiusNode,
    CampaignMatch,
    StructuralSimilarityMatch,
)


class FakeGraphStore:
    def __init__(
        self,
        blast_radius_results: tuple[BlastRadiusNode, ...] = (),
        campaign_results: tuple[CampaignMatch, ...] = (),
        similarity_results: tuple[StructuralSimilarityMatch, ...] = (),
    ) -> None:
        self.constraints_ensured = False
        self.assets: tuple[AssetNode, ...] = ()
        self.users: tuple[UserNode, ...] = ()
        self.techniques: tuple[TechniqueNode, ...] = ()
        self.playbooks: tuple[PlaybookNode, ...] = ()
        self.has_access_to_edges: tuple[HasAccessToEdge, ...] = ()
        self.seen_on_edges: tuple[SeenOnEdge, ...] = ()
        self.call_order: list[str] = []
        self._blast_radius_results = blast_radius_results
        self._campaign_results = campaign_results
        self._similarity_results = similarity_results
        self.blast_radius_calls: list[str] = []
        self.campaign_calls: list[tuple[str, str]] = []
        self.similarity_calls: list[str] = []

    async def ensure_constraints(self) -> None:
        self.constraints_ensured = True
        self.call_order.append("ensure_constraints")

    async def upsert_assets(self, nodes: tuple[AssetNode, ...]) -> None:
        self.assets = nodes
        self.call_order.append("upsert_assets")

    async def upsert_users(self, nodes: tuple[UserNode, ...]) -> None:
        self.users = nodes
        self.call_order.append("upsert_users")

    async def upsert_techniques(self, nodes: tuple[TechniqueNode, ...]) -> None:
        self.techniques = nodes
        self.call_order.append("upsert_techniques")

    async def upsert_playbooks(self, nodes: tuple[PlaybookNode, ...]) -> None:
        self.playbooks = nodes
        self.call_order.append("upsert_playbooks")

    async def upsert_has_access_to(self, edges: tuple[HasAccessToEdge, ...]) -> None:
        self.has_access_to_edges = edges
        self.call_order.append("upsert_has_access_to")

    async def upsert_seen_on(self, edges: tuple[SeenOnEdge, ...]) -> None:
        self.seen_on_edges = edges
        self.call_order.append("upsert_seen_on")

    async def blast_radius(self, asset_id: str) -> tuple[BlastRadiusNode, ...]:
        self.blast_radius_calls.append(asset_id)
        return self._blast_radius_results

    async def campaign_by_observable(
        self, observable_type: str, value: str
    ) -> tuple[CampaignMatch, ...]:
        self.campaign_calls.append((observable_type, value))
        return self._campaign_results

    async def structural_similarity(
        self, incident_id: str
    ) -> tuple[StructuralSimilarityMatch, ...]:
        self.similarity_calls.append(incident_id)
        return self._similarity_results
