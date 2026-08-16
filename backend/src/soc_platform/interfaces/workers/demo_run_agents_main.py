"""CLI entrypoint demonstrating the LangGraph skeleton (M24), the real
Parser Agent (M25), and now the real Correlation Agent (M26) end to end:
builds real UCSOs from real recent `normalized_events` rows the same way
`demo_build_context_main.py` (M20) does, then runs each one through the
real compiled 9-node graph — the composition root for a use case with no
HTTP endpoint yet (Module M32's dashboard work), same pattern as every
other `demo_*_main.py` in this directory.

`--limit` defaults to 3, not M24's original 10: every event now costs one
real Gemma call (Parser), against a free-tier key with real rate limits —
default to using it deliberately, override explicitly if you want more.
Correlation's real Memory Manager calls (Qdrant + Neo4j, both self-hosted)
have no such quota concern.

    python -m soc_platform.interfaces.workers.demo_run_agents_main --limit 3
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging

from soc_platform.agents.application.graph import compile_graph
from soc_platform.agents.domain.agent_state import initial_state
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
        prog="demo-run-agents",
        description="Runs the LangGraph skeleton + Parser/Correlation Agents over recent events.",
    )
    parser.add_argument("--limit", type=int, default=3)
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> None:
    configure_logging()
    args = parse_args(argv)
    settings = get_settings()

    try:
        llm = GemmaClient(api_key=settings.google_api_key, model=settings.gemma_model)
        logger.info("GOOGLE_API_KEY present — Parser will call Gemma (%s).", settings.gemma_model)
    except MissingApiKeyError:
        llm = None
        logger.info("GOOGLE_API_KEY not set — Parser will run in structural-only mode.")

    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    memory = MemoryManagerService(
        embedding_service=BgeEmbeddingService(),
        vector_store=vector_store,
        graph_store=graph_store,
    )

    graph = compile_graph(llm, memory)

    action_counts: dict[str, int] = {}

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

            final_state = None
            for event in events:
                ucso = await build_context.build(event)
                final_state = await graph.ainvoke(initial_state(ucso))

                report = final_state["report"]
                action_counts[report.recommended_action or "none"] = (
                    action_counts.get(report.recommended_action or "none", 0) + 1
                )

                parsed = final_state["parsed"]
                correlation = final_state["correlation"]
                mitre = final_state["mitre_mapping"]
                risk = final_state["risk_assessment"]
                decision = final_state["decision"]
                logger.info(
                    "%s | %s | nodes=%d | evidence=%d | narrative=%s | "
                    "blast_radius=%d campaign=%d | mitre=%s (retrieved=%s) | "
                    "risk=rule:%s/llm:%s->%s | decision=%s (playbooks=%s) | %s",
                    event.time.isoformat(),
                    event.activity_name,
                    len(final_state["completed_nodes"]),
                    len(final_state["evidence_log"]),
                    parsed.narrative if parsed else None,
                    len(correlation.blast_radius) if correlation else 0,
                    len(correlation.campaign_matches) if correlation else 0,
                    list(mitre.technique_ids) if mitre else [],
                    list(mitre.retrieved_candidate_ids) if mitre else [],
                    f"{risk.rule_component_score.value:.0f}" if risk else "?",
                    (
                        f"{risk.llm_component_score.value:.0f}"
                        if risk and risk.llm_component_score
                        else "-"
                    ),
                    f"{risk.final_score.value:.0f}" if risk else "?",
                    decision.recommended_action if decision else "?",
                    list(decision.retrieved_playbook_ids) if decision else [],
                    report.summary,
                )
    finally:
        await vector_store.close()
        await graph_store.close()

    logger.info(
        "Ran %d events through the graph. Action distribution: %s", len(events), action_counts
    )
    if final_state is not None:
        logger.info(
            "Example full final AgentState (summary):\n%s",
            json.dumps(
                {
                    "completed_nodes": final_state["completed_nodes"],
                    "evidence_log": [
                        {"description": e.description, "confidence": e.confidence.value}
                        for e in final_state["evidence_log"]
                    ],
                    "report": {
                        "summary": final_state["report"].summary,
                        "narrative": final_state["report"].narrative,
                        "risk_score": (
                            final_state["report"].risk_score.value
                            if final_state["report"].risk_score
                            else None
                        ),
                        "contributing_factors": [
                            {"factor": f.factor, "weight": f.weight, "description": f.description}
                            for f in final_state["report"].contributing_factors
                        ],
                        "recommended_action": final_state["report"].recommended_action,
                        "decision_reasoning": final_state["report"].decision_reasoning,
                        "mitre_techniques": final_state["report"].mitre_techniques,
                        "retrieved_mitre_candidate_ids": final_state[
                            "report"
                        ].retrieved_mitre_candidate_ids,
                        "retrieved_playbook_ids": final_state["report"].retrieved_playbook_ids,
                        "evidence_count": final_state["report"].evidence_count,
                        "confidence": final_state["report"].confidence.value,
                    },
                },
                indent=2,
                default=str,
            ),
        )


if __name__ == "__main__":
    asyncio.run(main())
