"""`mitre` router — `GET /api/v1/mitre/heatmap`
(docs/architecture/07-kafka-api-contract.md §4, Module M34's own new
endpoint; every prior router only implemented endpoints M31/M32 already
had a use for). Not part of `incidents.py`'s router: this resource is
`/api/v1/mitre/...`, not `/api/v1/incidents/...`, even though it reads
`incidents`/`reports` tables under the hood.

Deliberately does the reference-data enrichment (technique name/tactics)
here, in the router, rather than in `SqlAlchemyIncidentRepository`: the
raw per-technique counts come from `incidents`/`reports` tables (this
module's own), but the technique's name/tactics live in
`context_engine`'s `mitre_techniques` table — joining across that
boundary in SQL would blur which bounded context owns which table, so the
join happens in Python instead, over two independent repository calls.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.context_engine.infrastructure.repository import (
    SqlAlchemyMitreTechniqueRepository,
)
from soc_platform.incidents.domain.models import MitreHeatmapFilters
from soc_platform.incidents.infrastructure.repository import SqlAlchemyIncidentRepository
from soc_platform.interfaces.api.envelope import envelope
from soc_platform.interfaces.api.security import require_api_key
from soc_platform.platform_core.db import get_db_session

router = APIRouter(prefix="/api/v1/mitre", tags=["mitre"], dependencies=[Depends(require_api_key)])


@router.get("/heatmap")
async def get_mitre_heatmap(
    session: AsyncSession = Depends(get_db_session),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    mapped_by: str = Query(default="preliminary", pattern="^(preliminary|agent)$"),
) -> dict:
    """"Aggregated technique frequency, filters: date_from/to, mapped_by"
    — M7 §4's exact wording. Returns every technique this platform's
    ATT&CK reference set (`context_engine`'s `mitre_techniques` table,
    seeded in M19) knows about, `incident_count: 0` included — a real
    heatmap grid needs cold cells to render at all, not just the
    techniques that happened to match something. Any counted technique id
    *not* in the reference set (shouldn't happen — the MITRE Mapping
    Agent's candidate pool is built from this same reference data — but
    not assumed impossible) is appended with `name: null`, `tactics: []`
    rather than silently dropped.
    """
    incident_repository = SqlAlchemyIncidentRepository(session)
    technique_repository = SqlAlchemyMitreTechniqueRepository(session)

    filters = MitreHeatmapFilters(date_from=date_from, date_to=date_to, mapped_by=mapped_by)
    frequencies, total_incidents = await incident_repository.mitre_heatmap(filters)
    counts_by_id = {f.technique_id: f.incident_count for f in frequencies}

    reference = await technique_repository.list_all()
    known_ids = {t.technique_id for t in reference}

    data = [
        {
            "technique_id": technique.technique_id,
            "name": technique.name,
            "tactics": list(technique.tactics),
            "incident_count": counts_by_id.get(technique.technique_id, 0),
        }
        for technique in reference
    ]
    data.extend(
        {
            "technique_id": technique_id,
            "name": None,
            "tactics": [],
            "incident_count": count,
        }
        for technique_id, count in counts_by_id.items()
        if technique_id not in known_ids
    )
    data.sort(key=lambda row: row["incident_count"], reverse=True)

    return envelope(
        data,
        meta={
            "mapped_by": mapped_by,
            "total_incidents": total_incidents,
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
        },
    )
