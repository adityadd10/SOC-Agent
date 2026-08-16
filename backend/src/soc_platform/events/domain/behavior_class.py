"""Matches docs/architecture/03-event-schemas.md §4's `behavior_class` field
exactly. Lives in `events/domain/` (not `generator/domain/`) because it's part
of the `_synthetic_ground_truth` envelope contract itself
(events/domain/ground_truth.py) — a general Layer 1/2 concept any RawEvent
carries — not a generator-specific implementation detail. `BehaviorMix` (the
sampling logic that decides how often each class occurs during generation) is
a genuinely generator-specific concern and stays in
`generator/domain/behavior_mix.py`.
"""

from __future__ import annotations

from enum import StrEnum


class BehaviorClass(StrEnum):
    NORMAL = "normal"
    SUSPICIOUS = "suspicious"
    MALICIOUS = "malicious"
