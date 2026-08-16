"""SQLAlchemy-backed implementations of the ports in `events/domain/ports.py`.

Both repositories use Postgres's `INSERT ... ON CONFLICT DO NOTHING` (via
`sqlalchemy.dialects.postgresql.insert`) rather than try/except around
`IntegrityError` — the conflict is an expected, routine outcome here (a
redelivered raw event, a duplicate `dedup_key`), not an exceptional one, and
checking `result.rowcount` is one line vs. a rollback dance.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.events.domain.normalized_event import (
    Actor,
    Device,
    EventStatus,
    NetworkEndpoint,
    NormalizedEvent,
    Observable,
    Severity,
)
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.infrastructure.models import NormalizedEventModel, RawEventModel


class SqlAlchemyRawEventRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, raw_event: RawEvent) -> None:
        stmt = (
            pg_insert(RawEventModel)
            .values(
                id=raw_event.event_id,
                source_type=raw_event.source_type.value,
                ingestion_ts=raw_event.ingestion_ts,
                raw_payload=raw_event.raw_payload,
                synthetic_ground_truth=(
                    raw_event.ground_truth.to_payload()
                    if raw_event.ground_truth is not None
                    else None
                ),
            )
            .on_conflict_do_nothing(index_elements=["id"])
        )
        await self._session.execute(stmt)
        await self._session.commit()


class SqlAlchemyNormalizedEventRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, normalized_event: NormalizedEvent) -> bool:
        d = normalized_event
        stmt = (
            pg_insert(NormalizedEventModel)
            .values(
                id=d.normalized_event_id,
                raw_event_id=d.raw_event_id,
                dedup_key=d.dedup_key,
                category=d.category,
                category_uid=d.category_uid,
                class_name=d.class_name,
                class_uid=d.class_uid,
                activity_name=d.activity_name,
                time=d.time,
                ingested_at=d.ingested_at,
                severity=d.severity.value,
                status=d.status.value,
                actor=_actor_to_dict(d.actor),
                device=_device_to_dict(d.device),
                src_endpoint=_endpoint_to_dict(d.src_endpoint),
                dst_endpoint=_endpoint_to_dict(d.dst_endpoint),
                message=d.message,
                observables=[_observable_to_dict(o) for o in d.observables],
                unmapped=d.unmapped,
                synthetic_ground_truth=(
                    d.ground_truth.to_payload() if d.ground_truth is not None else None
                ),
            )
            .on_conflict_do_nothing(index_elements=["dedup_key"])
        )
        result = await self._session.execute(stmt)
        await self._session.commit()
        return result.rowcount > 0

    async def list_recent(self, limit: int) -> tuple[NormalizedEvent, ...]:
        result = await self._session.execute(
            select(NormalizedEventModel).order_by(NormalizedEventModel.time.desc()).limit(limit)
        )
        return tuple(_normalized_event_from_row(row) for row in result.scalars())


def _normalized_event_from_row(row: NormalizedEventModel) -> NormalizedEvent:
    """Inverse of `save()`'s field mapping — reconstructs the domain object
    from a stored row. `ground_truth` is deliberately NOT reconstructed here:
    this read path is for real operational use (the M20 demo, eventually
    agents), which per docs/architecture/03-event-schemas.md §4's access
    rule must never read `synthetic_ground_truth` to begin with.
    """
    actor = Actor(**row.actor) if row.actor else Actor()
    device = Device(**row.device) if row.device else None
    src_endpoint = NetworkEndpoint(**row.src_endpoint) if row.src_endpoint else None
    dst_endpoint = NetworkEndpoint(**row.dst_endpoint) if row.dst_endpoint else None
    observables = tuple(Observable(type=o["type"], value=o["value"]) for o in row.observables)

    return NormalizedEvent(
        raw_event_id=row.raw_event_id,
        category=row.category,
        category_uid=row.category_uid,
        class_name=row.class_name,
        class_uid=row.class_uid,
        activity_name=row.activity_name,
        time=row.time,
        ingested_at=row.ingested_at,
        severity=Severity(row.severity),
        status=EventStatus(row.status),
        message=row.message,
        actor=actor,
        device=device,
        src_endpoint=src_endpoint,
        dst_endpoint=dst_endpoint,
        observables=observables,
        unmapped=row.unmapped,
        ground_truth=None,
        dedup_key=row.dedup_key,
        normalized_event_id=row.id,
    )


def _actor_to_dict(actor: Actor) -> dict:
    return {
        "user_id": actor.user_id,
        "username": actor.username,
        "account_id": actor.account_id,
        "source_ip": actor.source_ip,
    }


def _device_to_dict(device: Device | None) -> dict | None:
    if device is None:
        return None
    return {"hostname": device.hostname, "ip": device.ip, "os": device.os}


def _endpoint_to_dict(endpoint: NetworkEndpoint | None) -> dict | None:
    if endpoint is None:
        return None
    return {"ip": endpoint.ip, "port": endpoint.port, "domain": endpoint.domain}


def _observable_to_dict(observable: Observable) -> dict:
    return {"type": observable.type, "value": observable.value}
