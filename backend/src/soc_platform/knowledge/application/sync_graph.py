"""The graph population use case: given the node/edge batches
`knowledge/infrastructure/graph_data_loaders.py` produced from Postgres,
ensure the schema (constraints/indexes) then upsert every node type before
any edge type — edges reference nodes by key, so nodes existing first (with
their synced attributes already set) means an edge upsert never has to
create a bare, attribute-less node as a side effect. Depends only on
`GraphStore` (`domain/graph_ports.py`); the composition root
(`interfaces/workers/sync_graph_main.py`) wires the real Neo4j adapter,
tests wire a fake.
"""

from __future__ import annotations

from dataclasses import dataclass

from soc_platform.knowledge.domain.graph_models import (
    AssetNode,
    HasAccessToEdge,
    PlaybookNode,
    SeenOnEdge,
    TechniqueNode,
    UserNode,
)
from soc_platform.knowledge.domain.graph_ports import GraphStore


@dataclass(frozen=True, slots=True)
class SyncResult:
    assets: int
    users: int
    techniques: int
    playbooks: int
    has_access_to_edges: int
    seen_on_edges: int


class SyncGraphUseCase:
    def __init__(self, graph_store: GraphStore) -> None:
        self._graph = graph_store

    async def sync(
        self,
        *,
        assets: tuple[AssetNode, ...],
        users: tuple[UserNode, ...],
        techniques: tuple[TechniqueNode, ...],
        playbooks: tuple[PlaybookNode, ...],
        has_access_to_edges: tuple[HasAccessToEdge, ...],
        seen_on_edges: tuple[SeenOnEdge, ...],
    ) -> SyncResult:
        await self._graph.ensure_constraints()

        await self._graph.upsert_assets(assets)
        await self._graph.upsert_users(users)
        await self._graph.upsert_techniques(techniques)
        await self._graph.upsert_playbooks(playbooks)

        await self._graph.upsert_has_access_to(has_access_to_edges)
        await self._graph.upsert_seen_on(seen_on_edges)

        return SyncResult(
            assets=len(assets),
            users=len(users),
            techniques=len(techniques),
            playbooks=len(playbooks),
            has_access_to_edges=len(has_access_to_edges),
            seen_on_edges=len(seen_on_edges),
        )
