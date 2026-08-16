"""Stratified sampling — pure, seeded, framework-free, so the exact same
labeled subset is reproducible across runs (matching `generator/
infrastructure/*.py`'s own reproducible-via-seed discipline, applied here
to *selecting from* an already-generated dataset rather than generating
one).
"""

from __future__ import annotations

import random

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.raw_event import RawEvent


def select_stratified_subset(
    candidates: list[RawEvent], *, per_class: int, seed: int
) -> list[RawEvent]:
    """Groups `candidates` by their real `ground_truth.behavior_class`
    and draws up to `per_class` from each of the three classes,
    deterministically (a fixed `random.Random(seed)` instance, not the
    global `random` module, so this never has a side effect on any other
    seeded process in the same run).

    Silently drawing fewer than `per_class` from a class that doesn't
    have enough candidates would misrepresent the resulting subset's
    real composition — that never happens quietly here: the caller gets
    back exactly what was actually available, and the eval report (M36's
    own summary) shows the real `by_behavior_class` counts rather than
    assuming the request was satisfied.

    Raises `ValueError` if a `RawEvent` without `ground_truth` is passed
    in — every M15 dataset row carries one; a missing one is a real bug
    in the caller, not something to skip past quietly.
    """
    rng = random.Random(seed)
    by_class: dict[BehaviorClass, list[RawEvent]] = {c: [] for c in BehaviorClass}
    for event in candidates:
        if event.ground_truth is None:
            raise ValueError(
                f"RawEvent {event.event_id} has no ground_truth — "
                "select_stratified_subset requires a labeled dataset."
            )
        by_class[event.ground_truth.behavior_class].append(event)

    selected: list[RawEvent] = []
    for behavior_class in BehaviorClass:
        pool = by_class[behavior_class]
        take = min(per_class, len(pool))
        selected.extend(rng.sample(pool, take))
    return selected
