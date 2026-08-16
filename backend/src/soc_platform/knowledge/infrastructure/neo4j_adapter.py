"""The only concrete `GraphStore` (domain/graph_ports.py) in v1, and the
only module in this codebase permitted to import the `neo4j` driver
(docs/architecture/02-folder-structure.md §3's Memory Manager gateway rule
— docs/architecture/05-neo4j-schema.md §2 makes explicit that this covers
writes as well as reads).

One `UNWIND`-based `MERGE` query per batch method — the standard Neo4j
idiom for bulk upserts, and one round trip per node/edge type regardless of
batch size.

The three read methods (`blast_radius`, `campaign_by_observable`,
`structural_similarity`, added Module M23) run docs/architecture/
05-neo4j-schema.md §5's three example queries verbatim — no query logic
invented here beyond translating the result rows into typed dataclasses.
"""

from __future__ import annotations

from neo4j import AsyncGraphDatabase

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

# The key property to read off whichever label a traversal in
# `blast_radius` lands on — mirrors docs/architecture/05-neo4j-schema.md
# §3's "key property" column.
_NODE_KEY_PROPERTY = {
    "User": "user_id",
    "Asset": "asset_id",
    "Incident": "incident_id",
    "Technique": "technique_id",
    "Observable": "value",
    "Playbook": "playbook_id",
}

# Exactly docs/architecture/05-neo4j-schema.md §6 — including
# `incident_id_unique` for a label with no nodes yet, since this is
# declarative schema setup, not data population (see graph_ports.py's
# `ensure_constraints` docstring).
_CONSTRAINTS = (
    "CREATE CONSTRAINT asset_id_unique IF NOT EXISTS "
    "FOR (a:Asset) REQUIRE a.asset_id IS UNIQUE",
    "CREATE CONSTRAINT user_id_unique IF NOT EXISTS FOR (u:User) REQUIRE u.user_id IS UNIQUE",
    "CREATE CONSTRAINT incident_id_unique IF NOT EXISTS "
    "FOR (i:Incident) REQUIRE i.incident_id IS UNIQUE",
    "CREATE CONSTRAINT technique_id_unique IF NOT EXISTS "
    "FOR (t:Technique) REQUIRE t.technique_id IS UNIQUE",
    "CREATE INDEX observable_lookup IF NOT EXISTS FOR (o:Observable) ON (o.value, o.type)",
)


class Neo4jGraphStore:
    def __init__(self, uri: str, user: str, password: str) -> None:
        self._driver = AsyncGraphDatabase.driver(uri, auth=(user, password))

    async def close(self) -> None:
        await self._driver.close()

    async def ensure_constraints(self) -> None:
        async with self._driver.session() as session:
            for statement in _CONSTRAINTS:
                await session.run(statement)

    async def upsert_assets(self, nodes: tuple[AssetNode, ...]) -> None:
        if not nodes:
            return
        async with self._driver.session() as session:
            await session.run(
                """
                UNWIND $nodes AS node
                MERGE (a:Asset {asset_id: node.asset_id})
                SET a.criticality = node.criticality, a.environment = node.environment
                """,
                nodes=[
                    {
                        "asset_id": n.asset_id,
                        "criticality": n.criticality,
                        "environment": n.environment,
                    }
                    for n in nodes
                ],
            )

    async def upsert_users(self, nodes: tuple[UserNode, ...]) -> None:
        if not nodes:
            return
        async with self._driver.session() as session:
            await session.run(
                """
                UNWIND $nodes AS node
                MERGE (u:User {user_id: node.user_id})
                SET u.is_privileged = node.is_privileged, u.department = node.department
                """,
                nodes=[
                    {
                        "user_id": n.user_id,
                        "is_privileged": n.is_privileged,
                        "department": n.department,
                    }
                    for n in nodes
                ],
            )

    async def upsert_techniques(self, nodes: tuple[TechniqueNode, ...]) -> None:
        if not nodes:
            return
        async with self._driver.session() as session:
            await session.run(
                """
                UNWIND $nodes AS node
                MERGE (t:Technique {technique_id: node.technique_id})
                SET t.name = node.name, t.tactics = node.tactics
                """,
                nodes=[
                    {"technique_id": n.technique_id, "name": n.name, "tactics": list(n.tactics)}
                    for n in nodes
                ],
            )

    async def upsert_playbooks(self, nodes: tuple[PlaybookNode, ...]) -> None:
        if not nodes:
            return
        async with self._driver.session() as session:
            await session.run(
                """
                UNWIND $nodes AS node
                MERGE (p:Playbook {playbook_id: node.playbook_id})
                SET p.title = node.title
                """,
                nodes=[{"playbook_id": n.playbook_id, "title": n.title} for n in nodes],
            )

    async def upsert_has_access_to(self, edges: tuple[HasAccessToEdge, ...]) -> None:
        if not edges:
            return
        async with self._driver.session() as session:
            # MATCH, not MERGE, on the endpoints: nodes are expected to
            # already exist (SyncGraphUseCase upserts nodes before edges) —
            # an edge whose endpoint is genuinely missing is silently
            # skipped for that one row (UNWIND continues), not an error, and
            # never creates a bare, attribute-less node as a side effect.
            await session.run(
                """
                UNWIND $edges AS edge
                MATCH (u:User {user_id: edge.user_id})
                MATCH (a:Asset {asset_id: edge.asset_id})
                MERGE (u)-[r:HAS_ACCESS_TO]->(a)
                SET r.since = edge.since
                """,
                edges=[
                    {"user_id": e.user_id, "asset_id": e.asset_id, "since": e.since}
                    for e in edges
                ],
            )

    async def upsert_seen_on(self, edges: tuple[SeenOnEdge, ...]) -> None:
        if not edges:
            return
        async with self._driver.session() as session:
            await session.run(
                """
                UNWIND $edges AS edge
                MATCH (a:Asset {asset_id: edge.asset_id})
                MERGE (o:Observable {value: edge.observable_value, type: edge.observable_type})
                MERGE (o)-[r:SEEN_ON]->(a)
                SET r.first_seen = edge.first_seen, r.last_seen = edge.last_seen
                """,
                edges=[
                    {
                        "observable_type": e.observable_type,
                        "observable_value": e.observable_value,
                        "asset_id": e.asset_id,
                        "first_seen": e.first_seen,
                        "last_seen": e.last_seen,
                    }
                    for e in edges
                ],
            )

    async def blast_radius(self, asset_id: str) -> tuple[BlastRadiusNode, ...]:
        async with self._driver.session() as session:
            result = await session.run(
                """
                MATCH (a:Asset {asset_id: $assetId})<-[:INVOLVES_ASSET]-(i:Incident)
                      -[:INVOLVES_USER|INVOLVES_OBSERVABLE*1..2]-(related)
                RETURN DISTINCT related
                """,
                assetId=asset_id,
            )
            records = [record async for record in result]

        nodes = []
        for record in records:
            node = record["related"]
            label = next(iter(node.labels), "Unknown")
            key_property = _NODE_KEY_PROPERTY.get(label)
            key = node.get(key_property) if key_property else None
            nodes.append(BlastRadiusNode(label=label, key=str(key)))
        return tuple(nodes)

    async def campaign_by_observable(
        self, observable_type: str, value: str
    ) -> tuple[CampaignMatch, ...]:
        async with self._driver.session() as session:
            result = await session.run(
                """
                MATCH (o:Observable {value: $value, type: $type})
                      <-[:INVOLVES_OBSERVABLE]-(i:Incident)
                RETURN i.incident_id AS incident_id, i.risk_score AS risk_score,
                       i.created_at AS created_at
                ORDER BY i.created_at DESC
                """,
                value=value,
                type=observable_type,
            )
            records = [record async for record in result]

        return tuple(
            CampaignMatch(
                incident_id=r["incident_id"],
                risk_score=r["risk_score"],
                created_at=r["created_at"].to_native() if r["created_at"] else None,
            )
            for r in records
        )

    async def structural_similarity(
        self, incident_id: str
    ) -> tuple[StructuralSimilarityMatch, ...]:
        async with self._driver.session() as session:
            result = await session.run(
                """
                MATCH (current:Incident {incident_id: $incidentId})-[:MAPPED_TO]->(t:Technique)
                      <-[:MAPPED_TO]-(other:Incident)
                WHERE other.incident_id <> $incidentId
                RETURN other.incident_id AS incident_id,
                       collect(t.technique_id) AS shared_techniques,
                       count(t) AS overlap_count
                ORDER BY overlap_count DESC
                LIMIT 10
                """,
                incidentId=incident_id,
            )
            records = [record async for record in result]

        return tuple(
            StructuralSimilarityMatch(
                incident_id=r["incident_id"],
                shared_techniques=tuple(r["shared_techniques"]),
                overlap_count=r["overlap_count"],
            )
            for r in records
        )
