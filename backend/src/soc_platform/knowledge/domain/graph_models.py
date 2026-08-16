"""Node/edge types for Module M22's Neo4j population — one dataclass per
label/relationship this module actually populates, matching
docs/architecture/05-neo4j-schema.md §3/§4's "synced attributes" columns
exactly. Framework-free (no `neo4j` driver import here — that's
`infrastructure/neo4j_adapter.py`'s job, the one place in this codebase
allowed to hold one).

Only the node/edge types this module can populate with **real** data are
here: `Asset`/`User`/`Technique`/`Playbook` nodes (Postgres, M18/M19/M21) and
`HAS_ACCESS_TO`/`SEEN_ON` edges (derived from real `normalized_events`, M17).
`Incident` nodes and every relationship touching one
(`INVOLVES_ASSET`/`INVOLVES_USER`/`INVOLVES_OBSERVABLE`/`MAPPED_TO`/
`SIMILAR_TO`/`HANDLED_WITH`) are M5 §3/§4 types with no writer until Module
M24's agents create the first incident — the same "don't populate a node
type nothing produces yet" call M20 made for `HistoricalContext`'s incident
fields.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class AssetNode:
    asset_id: str
    criticality: str
    environment: str


@dataclass(frozen=True, slots=True)
class UserNode:
    user_id: str
    is_privileged: bool
    department: str


@dataclass(frozen=True, slots=True)
class TechniqueNode:
    technique_id: str
    name: str
    tactics: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlaybookNode:
    playbook_id: str
    title: str


@dataclass(frozen=True, slots=True)
class HasAccessToEdge:
    """`(User)-[:HAS_ACCESS_TO]->(Asset)` — derived from real
    `normalized_events`, not asserted: every distinct (user, asset) pair an
    actual event's `actor`/`device` resolve to, `since` the earliest such
    event's `time`. Answers the Correlation Agent's future question "is this
    the user's normal asset, or a first-time access" with real history.
    """

    user_id: str
    asset_id: str
    since: datetime


@dataclass(frozen=True, slots=True)
class SeenOnEdge:
    """`(Observable)-[:SEEN_ON]->(Asset)` — likewise derived from real
    `normalized_events.observables`, not asserted.
    """

    observable_type: str
    observable_value: str
    asset_id: str
    first_seen: datetime
    last_seen: datetime
