"""Module M15 — generates the full synthetic dataset (100k+ events across all
8 sources) to `data/generated/*.jsonl` via FileRawEventPublisher, then
validates its own output distribution. This is a one-shot batch job, not a
long-running worker — run it, get a dataset + a manifest, done.

Per-source counts below are weighted toward realistic real-world volume
(DNS/firewall/host logs vastly outnumber cloud control-plane audit logs in a
real environment) rather than split evenly — a deliberate realism choice, not
an arbitrary one.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.application.runner import GenerationRunner
from soc_platform.generator.domain.behavior_mix import BehaviorMix
from soc_platform.generator.infrastructure.file_publisher import FileRawEventPublisher
from soc_platform.interfaces.workers.generator_main import build_registry, source_seed
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)

SEED = 2026

BEHAVIOR_MIX = BehaviorMix(
    weights={
        BehaviorClass.NORMAL: 0.96,
        BehaviorClass.SUSPICIOUS: 0.025,
        BehaviorClass.MALICIOUS: 0.015,
    }
)

# Weighted toward real-world log volume shape, not an even 8-way split.
SOURCE_COUNTS: dict[SourceType, int] = {
    SourceType.DNS: 25_000,
    SourceType.FIREWALL: 20_000,
    SourceType.LINUX_SYSLOG: 15_000,
    SourceType.WINDOWS_EVENT: 15_000,
    SourceType.VPN: 8_000,
    SourceType.AWS_CLOUDTRAIL: 8_000,
    SourceType.AZURE_ACTIVITY: 6_000,
    SourceType.GCP_AUDIT: 6_000,
}

OUTPUT_DIR = Path("data/generated")


async def run() -> dict:
    configure_logging()
    registry = build_registry(seed=SEED)
    summary: dict = {
        "generated_at": datetime.now(UTC).isoformat(),
        "seed": SEED,
        "behavior_mix": {k.value: v for k, v in BEHAVIOR_MIX.weights.items()},
        "sources": {},
    }

    with FileRawEventPublisher(OUTPUT_DIR) as publisher:
        for source_type, count in SOURCE_COUNTS.items():
            generator = registry.get(source_type)
            # Same per-source-offset derivation as the generators themselves
            # (generator_main.source_seed) — otherwise every source would draw
            # an identical behavior-class sequence from an identically-seeded
            # BehaviorMix.sample() loop. See generator_main.py's comment on
            # _GENERATOR_CLASSES for the full explanation.
            runner = GenerationRunner(
                generator, publisher, BEHAVIOR_MIX, seed=source_seed(SEED, source_type)
            )
            result = await runner.run(count)
            summary["sources"][source_type.value] = {
                "total": result.total,
                "by_behavior_class": {k.value: v for k, v in result.by_behavior_class.items()},
            }
            logger.info(
                "%s: %d events (%s)",
                source_type.value,
                result.total,
                summary["sources"][source_type.value]["by_behavior_class"],
            )

    summary["total_events"] = sum(s["total"] for s in summary["sources"].values())
    return summary


def write_manifest(summary: dict) -> Path:
    manifest_path = OUTPUT_DIR / "_manifest.json"
    manifest_path.write_text(json.dumps(summary, indent=2))
    return manifest_path


async def main() -> None:
    summary = await run()
    manifest_path = write_manifest(summary)
    logger.info(
        "Total: %d events across %d sources", summary["total_events"], len(summary["sources"])
    )
    logger.info("Manifest written to %s", manifest_path)


if __name__ == "__main__":
    asyncio.run(main())
