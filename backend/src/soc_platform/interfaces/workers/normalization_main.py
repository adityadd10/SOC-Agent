"""CLI entrypoint for the normalization worker
(docs/architecture/02-folder-structure.md §3's `interfaces/workers/`).

Reuses the backend-api Docker image with CMD overridden
(docs/architecture/02-folder-structure.md §1), same pattern as
`generator_main.py`: `python -m soc_platform.interfaces.workers.normalization_main`.

This is the composition root `normalization/application/registry.py`
explicitly deferred from Module M16: assembles a `MapperRegistry` with all 8
real mappers, wires it plus real Postgres repositories and Kafka
publishers/consumer into a `NormalizationPipeline`, and runs it as a
long-lived consumer (`normalization-group`, docs/architecture/
07-kafka-api-contract.md §1) subscribed to all 8 `raw.*` topics.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging

from aiokafka import AIOKafkaConsumer

from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.events.infrastructure.repository import (
    SqlAlchemyNormalizedEventRepository,
    SqlAlchemyRawEventRepository,
)
from soc_platform.normalization.application.pipeline import NormalizationPipeline, PipelineOutcome
from soc_platform.normalization.application.registry import MapperRegistry
from soc_platform.normalization.infrastructure.aws_cloudtrail_mapper import AwsCloudTrailMapper
from soc_platform.normalization.infrastructure.azure_activity_mapper import AzureActivityMapper
from soc_platform.normalization.infrastructure.dlq_publisher import KafkaDlqPublisher
from soc_platform.normalization.infrastructure.dns_mapper import DnsMapper
from soc_platform.normalization.infrastructure.firewall_mapper import FirewallMapper
from soc_platform.normalization.infrastructure.gcp_audit_mapper import GcpAuditMapper
from soc_platform.normalization.infrastructure.linux_syslog_mapper import LinuxSyslogMapper
from soc_platform.normalization.infrastructure.normalized_event_publisher import (
    KafkaNormalizedEventPublisher,
)
from soc_platform.normalization.infrastructure.vpn_mapper import VpnMapper
from soc_platform.normalization.infrastructure.windows_event_mapper import WindowsEventMapper
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.db import async_session_factory
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)

CONSUMER_GROUP = "normalization-group"

# One entry per registered mapper — the composition-root assembly that
# normalization/application/registry.py's docstring explicitly deferred to
# this module since Module M16.
_MAPPER_CLASSES: tuple[tuple[SourceType, type], ...] = (
    (SourceType.AWS_CLOUDTRAIL, AwsCloudTrailMapper),
    (SourceType.AZURE_ACTIVITY, AzureActivityMapper),
    (SourceType.GCP_AUDIT, GcpAuditMapper),
    (SourceType.WINDOWS_EVENT, WindowsEventMapper),
    (SourceType.LINUX_SYSLOG, LinuxSyslogMapper),
    (SourceType.FIREWALL, FirewallMapper),
    (SourceType.VPN, VpnMapper),
    (SourceType.DNS, DnsMapper),
)


def build_registry() -> MapperRegistry:
    registry = MapperRegistry()
    for source_type, mapper_cls in _MAPPER_CLASSES:
        registry.register(source_type, mapper_cls())
    return registry


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="normalization-worker",
        description="Live raw.* -> normalized.events normalization pipeline (Phase 4).",
    )
    parser.add_argument(
        "--max-messages",
        type=int,
        default=None,
        help="Exit after processing this many messages, instead of running forever "
        "(used for live validation and integration tests).",
    )
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> None:
    configure_logging()
    args = parse_args(argv)
    settings = get_settings()

    registry = build_registry()

    consumer = AIOKafkaConsumer(
        *(source_type.topic_name for source_type in SourceType),
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=CONSUMER_GROUP,
        auto_offset_reset="earliest",
        enable_auto_commit=True,
    )

    async with (
        consumer,
        KafkaNormalizedEventPublisher(settings.kafka_bootstrap_servers) as normalized_publisher,
        KafkaDlqPublisher(settings.kafka_bootstrap_servers) as dlq_publisher,
        async_session_factory() as session,
    ):
        pipeline = NormalizationPipeline(
            mapper_registry=registry,
            raw_event_repository=SqlAlchemyRawEventRepository(session),
            normalized_event_repository=SqlAlchemyNormalizedEventRepository(session),
            normalized_event_publisher=normalized_publisher,
            dlq_publisher=dlq_publisher,
        )

        counts: dict[PipelineOutcome, int] = dict.fromkeys(PipelineOutcome, 0)
        processed = 0

        async for message in consumer:
            envelope = json.loads(message.value)
            raw_event = RawEvent.from_envelope_dict(envelope)
            result = await pipeline.process(raw_event)
            counts[result.outcome] += 1
            processed += 1

            if processed % 500 == 0:
                logger.info("Processed %d messages: %s", processed, _summary(counts))

            if args.max_messages is not None and processed >= args.max_messages:
                break

        logger.info("Normalization worker stopping. Final counts: %s", _summary(counts))


def _summary(counts: dict[PipelineOutcome, int]) -> dict:
    return {outcome.value: n for outcome, n in counts.items()}


if __name__ == "__main__":
    asyncio.run(main())
