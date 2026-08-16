"""Retrieval types for Module M23 — the Memory Manager's actual output
shapes. `RetrievedDocument` matches
docs/architecture/06-qdrant-design.md §6's retrieval contract exactly:
`{text, score, payload, source_ref}`. The three graph-query result types
match docs/architecture/05-neo4j-schema.md §5's three example queries, in
the same order they're defined there.

`CampaignMatch` and `StructuralSimilarityMatch` will only ever be populated
starting Module M24 — both queries traverse through `Incident` nodes, which
have no writer until then (see `knowledge/README.md`'s "Incident nodes:
deliberately absent" section, M22). The types and the query logic exist now
because M5's schema design is already finished and this is the module
tasked with implementing retrieval against it; the *data* catches up later,
same as `HistoricalContext`'s incident fields (M20).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class CollectionName(StrEnum):
    """The only two Qdrant collections that exist, per
    docs/architecture/06-qdrant-design.md §2 — an enum-like literal, not a
    bare string, so `retrieve()` can't be pointed at a typo'd collection
    name.
    """

    KNOWLEDGE_DOCS = "knowledge_docs"
    INCIDENT_HISTORY = "incident_history"


@dataclass(frozen=True, slots=True)
class RetrievedDocument:
    text: str
    score: float
    payload: dict
    source_ref: str


@dataclass(frozen=True, slots=True)
class BlastRadiusNode:
    """One node reachable from the queried asset within the schema's
    blast-radius query (M5 §5, query 1) — `label` is whichever of
    `User`/`Asset`/`Observable`/`Incident` the traversal landed on, `key` is
    that label's key property value.
    """

    label: str
    key: str


@dataclass(frozen=True, slots=True)
class CampaignMatch:
    """One row of M5 §5's campaign-detection query — another incident that
    shares the queried observable.
    """

    incident_id: str
    risk_score: float
    created_at: datetime


@dataclass(frozen=True, slots=True)
class StructuralSimilarityMatch:
    """One row of M5 §5's structural-similarity query — another incident
    that shares one or more MITRE techniques with the queried incident.
    """

    incident_id: str
    shared_techniques: tuple[str, ...]
    overlap_count: int
