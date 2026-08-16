"""The only concrete `HistoricalContextRepository` (domain/ports.py) in v1.
`similar_event_count_24h` is a real query against `normalized_events` (M17)
— genuinely populated data, no incidents required.
`related_incident_ids`/`related_alert_ids` are hardcoded empty: the
`incidents` table (M4 §3) has no rows until Module M24's agents create the
first one, and this module isn't the place to build that table early (see
this module's README for the reasoning) — an honest, documented gap, not a
forgotten TODO.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.context_engine.domain.models import HistoricalContext
from soc_platform.events.domain.normalized_event import NormalizedEvent

_SIMILAR_EVENT_WINDOW = timedelta(hours=24)

_SIMILAR_EVENT_COUNT_QUERY = text(
    """
    SELECT count(*)
    FROM normalized_events
    WHERE category = :category
      AND class_name = :class_name
      AND time BETWEEN :window_start AND :event_time
      AND id != :self_id
      AND (
        (
          CAST(:actor_user_id AS text) IS NOT NULL
          AND actor ->> 'user_id' = CAST(:actor_user_id AS text)
        )
        OR (
          CAST(:hostname AS text) IS NOT NULL
          AND device ->> 'hostname' = CAST(:hostname AS text)
        )
      )
    """
)


class SqlAlchemyHistoricalContextRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def build(self, event: NormalizedEvent) -> HistoricalContext:
        actor_user_id = event.actor.user_id if event.actor else None
        hostname = event.device.hostname if event.device else None

        if actor_user_id is None and hostname is None:
            # Nothing to correlate against — every event ever shares
            # "unknown entity" with every other, which isn't a real signal.
            count = 0
        else:
            result = await self._session.execute(
                _SIMILAR_EVENT_COUNT_QUERY,
                {
                    "category": event.category,
                    "class_name": event.class_name,
                    "window_start": event.time - _SIMILAR_EVENT_WINDOW,
                    "event_time": event.time,
                    "self_id": event.normalized_event_id,
                    "actor_user_id": actor_user_id,
                    "hostname": hostname,
                },
            )
            count = result.scalar_one()

        return HistoricalContext(
            similar_event_count_24h=count,
            related_incident_ids=(),
            related_alert_ids=(),
        )
