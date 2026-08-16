"""Requires the real M15 dataset on disk (`data/generated/*.jsonl`, bind-
mounted into the container the same way `data/README.md` documents for
every other worker that touches it) — belongs in tests/integration/, not
beside `evaluation`'s fake-backed unit tests, per docs/architecture/
02-folder-structure.md §5.

Deliberately spends **zero** Gemma calls: this only proves the loader's
real file-reading + `RawEvent.from_envelope_dict()` round-trip and a real
OCSF mapper's `map()` call integrate correctly against real dataset rows
— no LLM, no Postgres, no Qdrant/Neo4j involved.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from soc_platform.evaluation.infrastructure.dataset_loader import (
    load_all_raw_events,
    load_raw_events,
)
from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.source_type import SourceType
from soc_platform.normalization.infrastructure.windows_event_mapper import WindowsEventMapper

DATASET_DIR = Path("data/generated")

pytestmark = pytest.mark.skipif(
    not DATASET_DIR.exists(),
    reason=f"{DATASET_DIR} not present — see data/README.md to generate it",
)


def test_load_raw_events_reads_real_labeled_rows_from_disk() -> None:
    events = list(load_raw_events(DATASET_DIR, SourceType.WINDOWS_EVENT))

    assert len(events) > 0
    assert all(e.ground_truth is not None for e in events)
    behavior_classes = {e.ground_truth.behavior_class for e in events}
    # A real 25k-row generated file should contain all three classes.
    assert behavior_classes == set(BehaviorClass)


def test_a_real_loaded_event_maps_correctly_through_the_real_mapper() -> None:
    events = list(load_raw_events(DATASET_DIR, SourceType.WINDOWS_EVENT))
    malicious_event = next(
        e for e in events if e.ground_truth.behavior_class == BehaviorClass.MALICIOUS
    )

    normalized = WindowsEventMapper().map(malicious_event)

    # Never reads ground_truth (M16's own proven rule) — mapping succeeds
    # using only the real raw_payload, same as production.
    assert normalized.category_uid == 3
    assert normalized.activity_name


def test_load_all_raw_events_pools_across_every_source() -> None:
    events = load_all_raw_events(DATASET_DIR)

    source_types = {e.source_type for e in events}
    assert len(source_types) == len(list(SourceType))
    assert len(events) > 90_000  # the real M15 dataset is ~103k rows
