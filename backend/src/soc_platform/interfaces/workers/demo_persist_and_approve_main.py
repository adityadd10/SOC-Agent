"""CLI entrypoint demonstrating Module M31 end to end: builds a real UCSO
from a real recent `normalized_events` row (same `BuildContextUseCase`
every prior demo script uses), runs it through the real compiled graph via
`PersistAgentRunUseCase` (real `astream` per-node capture, real Postgres
writes across `incidents`/`agent_runs`/`agent_run_steps`/
`risk_assessments`/`decisions`/`reports`), then runs Layer 7 validation
and prints the resulting incident id — the id an operator then uses to
exercise the real HTTP endpoints (`GET /api/v1/incidents/{id}`,
`POST /api/v1/incidents/{id}/approve`) directly against the running
`backend-api` container, the same "prove it through the real delivery
mechanism, not just the use case" discipline every other module's live
validation has used.

`--limit` defaults to 1, not M25-M30's 3 — every event now costs up to 5
real Gemma calls (Parser/MITRE Mapping/Risk Assessment/Decision/Report)
*and* a real multi-table Postgres write; default to the smallest useful
number.

    python -m soc_platform.interfaces.workers.demo_persist_and_approve_main
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from soc_platform.agents.application.graph import compile_graph
from soc_platform.agents.infrastructure.gemma_client import GemmaClient, MissingApiKeyError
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
from soc_platform.events.infrastructure.repository import SqlAlchemyNormalizedEventRepository
from soc_platform.incidents.application.persist_agent_run import PersistAgentRunUseCase
from soc_platform.incidents.infrastructure.redis_publisher import RedisIncidentEventPublisher
from soc_platform.incidents.infrastructure.repository import SqlAlchemyIncidentRepository
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.infrastructure.bge_embedding_service import BgeEmbeddingService
from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.knowledge.infrastructure.qdrant_adapter import QdrantVectorStore
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.db import async_session_factory
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="demo-persist-and-approve",
        description="Persists a real graph run as an incident, ready for the approve endpoint.",
    )
    parser.add_argument("--limit", type=int, default=1)
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> None:
    configure_logging()
    args = parse_args(argv)
    settings = get_settings()

    try:
        llm = GemmaClient(api_key=settings.google_api_key, model=settings.gemma_model)
    except MissingApiKeyError:
        llm = None
        logger.info("GOOGLE_API_KEY not set — the graph will run in structural-only mode.")

    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    memory = MemoryManagerService(BgeEmbeddingService(), vector_store, graph_store)
    graph = compile_graph(llm, memory)
    publisher = RedisIncidentEventPublisher(settings.redis_url)

    try:
        async with async_session_factory() as session:
            events = await SqlAlchemyNormalizedEventRepository(session).list_recent(args.limit)

            build_context = BuildContextUseCase(
                asset_repository=SqlAlchemyAssetRepository(session),
                user_repository=SqlAlchemyUserRepository(session),
                threat_intel_service=MockThreatIntelService(),
                geo_ip_service=MockGeoIpService(),
                historical_context_repository=SqlAlchemyHistoricalContextRepository(session),
            )
            persist_use_case = PersistAgentRunUseCase(
                graph=graph,
                repository=SqlAlchemyIncidentRepository(session),
                model_used=settings.gemma_model,
                publisher=publisher,
            )

            for event in events:
                ucso = await build_context.build(event)
                incident_id, final_state = await persist_use_case.run(ucso)

                decision = final_state.get("decision")
                report = final_state.get("report")
                logger.info(
                    "Persisted incident %s | %s | decision=%s | steps=%d",
                    incident_id,
                    event.activity_name,
                    decision.recommended_action if decision else "?",
                    len(final_state["completed_nodes"]),
                )
                if report:
                    logger.info("Report narrative: %s", report.narrative)
                logger.info(
                    "Try it live: curl -H 'X-API-Key: %s' http://localhost:8000/api/v1/incidents/%s",
                    settings.api_key,
                    incident_id,
                )
    finally:
        await vector_store.close()
        await graph_store.close()
        await publisher.close()


if __name__ == "__main__":
    asyncio.run(main())
