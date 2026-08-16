"""CLI entrypoint for Module M36's evaluation harness — CLAUDE.md's v1
scope line, implemented literally: "Evaluation harness runs against a
labeled subset, not the full 100k."

Draws a stratified subset (`--per-class` events from each of `normal`/
`suspicious`/`malicious`, deterministic via `--seed`) from the real M15
bulk-generated dataset (`data/generated/*.jsonl`), runs *every* sample
through the real production pipeline — the same `MapperRegistry`,
`BuildContextUseCase`, and compiled 9-node LangGraph every other
`demo_*_main.py` in this directory uses, wired identically — and scores
each real prediction against that sample's own real `ground_truth`.

**Deliberately does not persist anything to Postgres.** No `incidents`/
`agent_runs`/`agent_run_steps` row is written for any evaluation sample:
this is a scoring run over synthetic data, not real production traffic,
and writing 24+ synthetic "incidents" into the same tables the dashboard
(M32-M35) renders would pollute what an analyst sees there with rows no
analyst asked for. The evaluation report (JSON, `--output`) is this
module's own durable record instead.

Every event still real-calls Gemma (Parser/MITRE Mapping/Risk Assessment/
Decision/Report — 5 calls per event, same as every other live-validated
module since M25): default `--per-class 8` means 24 events, ~120 real
calls — a deliberate, one-time cost for the one module whose entire job
is a real accuracy measurement, not a quota accident. Gemma via Google AI
Studio has no paid tier for this model family (confirmed live, M25), so
this is a genuine $0.00 run, not a quota risk in the "will get billed"
sense — only in the "free-tier rate limits" sense the project's
"use it wisely" instruction has always been about.

    python -m soc_platform.interfaces.workers.run_evaluation_main --per-class 8
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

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
from soc_platform.evaluation.application.run_evaluation import RunEvaluationUseCase
from soc_platform.evaluation.domain.metrics import compute_summary
from soc_platform.evaluation.domain.models import EvaluationSummary, SampleResult
from soc_platform.evaluation.domain.sampling import select_stratified_subset
from soc_platform.evaluation.infrastructure.dataset_loader import load_all_raw_events
from soc_platform.evaluation.infrastructure.usage_tracking_llm_client import (
    UsageTrackingLlmClient,
)
from soc_platform.interfaces.workers.normalization_main import build_registry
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
        prog="run-evaluation",
        description="Scores the real pipeline against a labeled subset of the M15 dataset.",
    )
    parser.add_argument("--per-class", type=int, default=8)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--dataset-dir", type=Path, default=Path("data/generated"))
    parser.add_argument("--output", type=Path, default=Path("data/evaluation/latest_run.json"))
    return parser.parse_args(argv)


def _print_summary(summary: EvaluationSummary) -> None:
    def pct(value: float | None) -> str:
        return f"{value * 100:.1f}%" if value is not None else "n/a"

    logger.info("=" * 60)
    logger.info(
        "Evaluation summary — %d samples (%d errored)", summary.sample_count, summary.error_count
    )
    logger.info("By behavior class: %s", summary.by_behavior_class)
    logger.info("-" * 60)
    logger.info(
        "Confusion matrix — TP=%d FP=%d TN=%d FN=%d",
        summary.true_positives,
        summary.false_positives,
        summary.true_negatives,
        summary.false_negatives,
    )
    logger.info(
        "Precision: %s | Recall: %s | F1: %s",
        pct(summary.precision),
        pct(summary.recall),
        pct(summary.f1),
    )
    logger.info("Suppression rate: %s", pct(summary.suppression_rate))
    logger.info(
        "Latency — avg: %.0fms | p95: %.0fms", summary.avg_latency_ms, summary.p95_latency_ms
    )
    logger.info(
        "Cost — total tokens: %d | total cost: $%.4f (usage unavailable for %d sample(s))",
        summary.total_tokens,
        summary.total_cost_usd,
        summary.usage_unavailable_count,
    )
    logger.info("Recommended actions: %s", summary.recommended_action_counts)
    logger.info("=" * 60)


async def main(argv: list[str] | None = None) -> None:
    configure_logging()
    args = parse_args(argv)
    settings = get_settings()

    usage_tracker: UsageTrackingLlmClient | None = None
    try:
        gemma_client = GemmaClient(api_key=settings.google_api_key, model=settings.gemma_model)
        usage_tracker = UsageTrackingLlmClient(gemma_client)
        llm = usage_tracker
        logger.info(
            "GOOGLE_API_KEY present — full pipeline will call Gemma (%s).", settings.gemma_model
        )
    except MissingApiKeyError:
        llm = None
        logger.info("GOOGLE_API_KEY not set — running in structural-only mode (degraded metrics).")

    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    memory = MemoryManagerService(
        embedding_service=BgeEmbeddingService(), vector_store=vector_store, graph_store=graph_store
    )
    graph = compile_graph(llm, memory)
    mapper_registry = build_registry()

    logger.info("Loading labeled dataset from %s ...", args.dataset_dir)
    candidates = load_all_raw_events(args.dataset_dir)
    logger.info("Loaded %d labeled candidates across all sources.", len(candidates))

    subset = select_stratified_subset(candidates, per_class=args.per_class, seed=args.seed)
    logger.info("Selected %d samples (target %d per class).", len(subset), args.per_class)

    results: list[SampleResult] = []
    try:
        async with async_session_factory() as session:
            build_context = BuildContextUseCase(
                asset_repository=SqlAlchemyAssetRepository(session),
                user_repository=SqlAlchemyUserRepository(session),
                threat_intel_service=MockThreatIntelService(),
                geo_ip_service=MockGeoIpService(),
                historical_context_repository=SqlAlchemyHistoricalContextRepository(session),
            )
            use_case = RunEvaluationUseCase(
                mapper_registry=mapper_registry,
                build_context=build_context,
                graph=graph,
                usage_tracker=usage_tracker,
            )
            # One sample at a time (not `use_case.run(subset)` in one call)
            # so progress logs interleave with each sample's real work —
            # a 24-sample run takes long enough (5 real Gemma calls each)
            # that logging nothing until the very end would make a live
            # run look stalled for many minutes at a time.
            for i, sample in enumerate(subset, start=1):
                (result,) = await use_case.run([sample])
                results.append(result)
                logger.info(
                    "[%d/%d] %s | actual=%s | predicted=%s | action=%s | %.0fms%s",
                    i,
                    len(subset),
                    sample.source_type.value,
                    result.behavior_class.value,
                    result.predicted_status,
                    result.recommended_action,
                    result.latency_ms,
                    f" | ERROR: {result.error}" if result.error else "",
                )
    finally:
        await vector_store.close()
        await graph_store.close()

    summary = compute_summary(results)
    _print_summary(summary)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "per_class": args.per_class,
        "seed": args.seed,
        "summary": dataclasses.asdict(summary),
        "samples": [
            {
                **dataclasses.asdict(r),
                "event_id": str(r.event_id),
                "behavior_class": r.behavior_class.value,
            }
            for r in results
        ],
    }
    args.output.write_text(json.dumps(report, indent=2))
    logger.info("Wrote evaluation report to %s", args.output)


if __name__ == "__main__":
    asyncio.run(main())
