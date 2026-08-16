"""CLI entrypoint demonstrating Module M20's `BuildContextUseCase` end to
end: reads real recent rows back off `normalized_events` (M17) and builds a
full UCSO for each, using the real Postgres repositories (M18-M20) and the
real mock TI/GeoIP services (M19) — the composition root for a use case that
has no HTTP endpoint yet (that's Module M32's dashboard work), the same
pattern as `normalization_main.py`.

    python -m soc_platform.interfaces.workers.demo_build_context_main --limit 10
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging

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
from soc_platform.platform_core.db import async_session_factory
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="demo-build-context",
        description="Builds a UCSO for the N most recent normalized events (Phase 5 demo).",
    )
    parser.add_argument("--limit", type=int, default=10)
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> None:
    configure_logging()
    args = parse_args(argv)

    async with async_session_factory() as session:
        events = await SqlAlchemyNormalizedEventRepository(session).list_recent(args.limit)

        use_case = BuildContextUseCase(
            asset_repository=SqlAlchemyAssetRepository(session),
            user_repository=SqlAlchemyUserRepository(session),
            threat_intel_service=MockThreatIntelService(),
            geo_ip_service=MockGeoIpService(),
            historical_context_repository=SqlAlchemyHistoricalContextRepository(session),
        )

        completeness_totals = {"asset": 0, "actor": 0, "threat_intel": 0, "geo": 0}
        for event in events:
            ucso = await use_case.build(event)
            completeness = ucso.context_metadata.enrichment_completeness
            for field in completeness_totals:
                if getattr(completeness, field):
                    completeness_totals[field] += 1

            logger.info(
                "%s | %s/%s | severity=%s | asset=%s | actor=%s | ti=%s | geo_anomalous=%s | "
                "candidates=%s | similar_24h=%d",
                event.time.isoformat(),
                event.category,
                event.class_name,
                event.severity.value,
                ucso.asset.asset_id if ucso.asset else None,
                ucso.actor.username if ucso.actor else None,
                ucso.threat_intel.ip_reputation.value,
                ucso.geo.is_anomalous_location if ucso.geo else None,
                list(ucso.preliminary_mitre_candidates),
                ucso.historical_context.similar_event_count_24h,
            )

    logger.info(
        "Built %d UCSOs. Completeness: %s",
        len(events),
        {k: f"{v}/{len(events)}" for k, v in completeness_totals.items()},
    )
    if events:
        logger.info("Example full UCSO:\n%s", json.dumps(ucso.to_dict(), indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
