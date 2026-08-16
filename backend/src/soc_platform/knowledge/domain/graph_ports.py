"""`GraphStore` — Module M22's write port onto Neo4j, extended in Module M23
with the three read queries docs/architecture/05-neo4j-schema.md §5 pins
(blast radius, campaign detection, structural similarity). Kept separate
from `ports.py` (M21's `EmbeddingService`/`VectorStore`) since these are a
genuinely different concern (graph population/query vs. vector ingestion),
not because of any dependency-direction reason. Implemented only in
`knowledge/infrastructure/neo4j_adapter.py` — the one place in this codebase
allowed to import the `neo4j` driver.

Batch methods (`tuple[...]` in, one call), not one call per node/edge — a
population run touches every asset/user/technique/playbook at once, and a
single `UNWIND`-based Cypher query per batch is both the natural Neo4j idiom
and materially faster than N round trips.
"""

from __future__ import annotations

from typing import Protocol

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


class GraphStore(Protocol):
    async def ensure_constraints(self) -> None:
        """Idempotent — the exact constraints/indexes from
        docs/architecture/05-neo4j-schema.md §6, including
        `incident_id_unique` even though no `Incident` node exists yet:
        this is declarative schema setup, safe to apply to an empty label,
        not data population.
        """
        ...

    async def upsert_assets(self, nodes: tuple[AssetNode, ...]) -> None: ...
    async def upsert_users(self, nodes: tuple[UserNode, ...]) -> None: ...
    async def upsert_techniques(self, nodes: tuple[TechniqueNode, ...]) -> None: ...
    async def upsert_playbooks(self, nodes: tuple[PlaybookNode, ...]) -> None: ...
    async def upsert_has_access_to(self, edges: tuple[HasAccessToEdge, ...]) -> None: ...
    async def upsert_seen_on(self, edges: tuple[SeenOnEdge, ...]) -> None: ...

    async def blast_radius(self, asset_id: str) -> tuple[BlastRadiusNode, ...]:
        """M5 §5, query 1. Empty on real data until Module M24 populates
        `Incident`/`INVOLVES_ASSET` — the traversal starts from an incident
        touching this asset, and no incident exists yet.
        """
        ...

    async def campaign_by_observable(
        self, observable_type: str, value: str
    ) -> tuple[CampaignMatch, ...]:
        """M5 §5, query 2. Same caveat as `blast_radius`."""
        ...

    async def structural_similarity(
        self, incident_id: str
    ) -> tuple[StructuralSimilarityMatch, ...]:
        """M5 §5, query 3. Same caveat as `blast_radius`."""
        ...
