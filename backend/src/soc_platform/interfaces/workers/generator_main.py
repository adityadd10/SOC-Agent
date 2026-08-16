"""CLI entrypoint for the synthetic event generator
(docs/architecture/02-folder-structure.md §3's `interfaces/workers/`).

Reuses the backend-api Docker image with CMD overridden
(docs/architecture/02-folder-structure.md §1) — this file is that override's
target: `python -m soc_platform.interfaces.workers.generator_main ...`.

As of Module M14, all 8 v1 sources are registered and real. Argument parsing,
behavior-mix sampling, and Kafka publishing were all real and validated since
Module M12 — see tests/generator/.
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.application.registry import GeneratorRegistry
from soc_platform.generator.application.runner import GenerationRunner
from soc_platform.generator.domain.behavior_mix import BehaviorMix
from soc_platform.generator.infrastructure.aws_cloudtrail import AwsCloudTrailGenerator
from soc_platform.generator.infrastructure.azure_activity import AzureActivityGenerator
from soc_platform.generator.infrastructure.dns import DnsGenerator
from soc_platform.generator.infrastructure.firewall import FirewallGenerator
from soc_platform.generator.infrastructure.gcp_audit import GcpAuditGenerator
from soc_platform.generator.infrastructure.kafka_publisher import KafkaRawEventPublisher
from soc_platform.generator.infrastructure.linux_syslog import LinuxSyslogGenerator
from soc_platform.generator.infrastructure.vpn import VpnGenerator
from soc_platform.generator.infrastructure.windows_event import WindowsEventGenerator
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)


# One entry per registered source. A fixed, stable offset per source (not
# just the same base seed reused 8 times) matters the moment more than one
# generator's output is compared or consumed together in one process — e.g.
# Module M15's bulk run, which builds every source's GenerationRunner from
# the same base seed. Two `random.Random` instances seeded identically and
# stepped through the *same* call pattern (which is exactly what
# GenerationRunner.run does for BehaviorMix.sample) produce the *same*
# sequence — without a per-source offset, every source's behavior-class
# sequence (normal/suspicious/malicious draw order) would be identical up to
# whichever source has the shorter run, a spurious cross-source correlation
# nothing in the real world would produce.
_GENERATOR_CLASSES: tuple[tuple[SourceType, type], ...] = (
    (SourceType.AWS_CLOUDTRAIL, AwsCloudTrailGenerator),
    (SourceType.AZURE_ACTIVITY, AzureActivityGenerator),
    (SourceType.GCP_AUDIT, GcpAuditGenerator),
    (SourceType.WINDOWS_EVENT, WindowsEventGenerator),
    (SourceType.LINUX_SYSLOG, LinuxSyslogGenerator),
    (SourceType.FIREWALL, FirewallGenerator),
    (SourceType.VPN, VpnGenerator),
    (SourceType.DNS, DnsGenerator),
)


def source_seed(base_seed: int | None, source_type: SourceType) -> int | None:
    """Derives a per-source seed from one base seed, stable across processes
    (order of `_GENERATOR_CLASSES` is fixed, not dict/set iteration order).
    `None` in, `None` out — an unseeded run stays genuinely unseeded.
    """
    if base_seed is None:
        return None
    offset = next(i for i, (st, _) in enumerate(_GENERATOR_CLASSES) if st == source_type)
    return base_seed + offset


def build_registry(seed: int | None = None) -> GeneratorRegistry:
    """Assembled here, not in application/, so every generator's registration
    is a one-line addition to `_GENERATOR_CLASSES` — never a change to the
    registry or runner themselves. `seed` is threaded through (via
    `source_seed`) to every generator so a `--seed` on the CLI makes the
    *entire* run reproducible, not just which behavior class got sampled.
    """
    registry = GeneratorRegistry()
    for source_type, generator_cls in _GENERATOR_CLASSES:
        registry.register(source_type, generator_cls(seed=source_seed(seed, source_type)))
    return registry


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="generator",
        description="Synthetic security event generator (Phase 3).",
    )
    parser.add_argument(
        "--source",
        required=True,
        choices=[s.value for s in SourceType],
        help="Which source to generate events for.",
    )
    parser.add_argument("--count", required=True, type=int, help="Number of events to generate.")
    parser.add_argument(
        "--behavior-mix",
        default="normal=0.95,suspicious=0.03,malicious=0.02",
        help="Comma-separated 'class=weight' pairs, must sum to 1.0.",
    )
    parser.add_argument(
        "--seed", type=int, default=None, help="Random seed, for a reproducible run."
    )
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> None:
    configure_logging()
    args = parse_args(argv)
    settings = get_settings()

    source_type = SourceType(args.source)
    behavior_mix = BehaviorMix.parse(args.behavior_mix)
    registry = build_registry(seed=args.seed)
    generator = registry.get(source_type)  # all 8 v1 sources registered as of M14

    async with KafkaRawEventPublisher(settings.kafka_bootstrap_servers) as publisher:
        runner = GenerationRunner(generator, publisher, behavior_mix, seed=args.seed)
        result = await runner.run(args.count)

    logger.info(
        "Generated %d events for %s: %s",
        result.total,
        source_type.value,
        {k.value: v for k, v in result.by_behavior_class.items()},
    )


if __name__ == "__main__":
    asyncio.run(main())
