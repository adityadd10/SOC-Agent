"""Reads the M15 bulk-generated dataset (`data/generated/*.jsonl`) back
into real `RawEvent` objects, ground truth included —
`RawEvent.from_envelope_dict()` (`events/domain/raw_event.py`) is the
exact inverse of what `FileRawEventPublisher` (Module M15) wrote, so this
is reading the dataset's own real wire shape, not a bespoke evaluation
format invented on top of it.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType

# One file per source, exactly `bulk_generate_main.py`'s (M15) own output
# naming — `f"{source_type.value}.jsonl"` in `data/generated/`.
ALL_SOURCE_TYPES: tuple[SourceType, ...] = tuple(SourceType)


def load_raw_events(dataset_dir: Path, source_type: SourceType) -> Iterator[RawEvent]:
    """Only yields events that carry real `ground_truth` — every M15 row
    should, but a defensively-honest evaluation harness doesn't assume a
    dataset file it didn't generate itself is perfectly formed."""
    path = dataset_dir / f"{source_type.value}.jsonl"
    if not path.exists():
        return
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            envelope = json.loads(line)
            event = RawEvent.from_envelope_dict(envelope)
            if event.ground_truth is not None:
                yield event


def load_all_raw_events(dataset_dir: Path) -> list[RawEvent]:
    """Every labeled event across all 8 sources — the full candidate pool
    `select_stratified_subset()` (`evaluation/domain/sampling.py`) draws
    the labeled subset from, cross-source rather than one file at a time,
    matching a real SOC's traffic mix rather than one log source's."""
    events: list[RawEvent] = []
    for source_type in ALL_SOURCE_TYPES:
        events.extend(load_raw_events(dataset_dir, source_type))
    return events
