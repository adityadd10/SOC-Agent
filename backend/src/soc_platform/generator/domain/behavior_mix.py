"""The mix that controls how often each BehaviorClass occurs in a generation
run. `BehaviorClass` itself lives in `events/domain/behavior_class.py` (it's
part of the general RawEvent/ground-truth contract); this sampling logic is
generator-specific and stays here.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.shared_kernel.domain.value_objects import DomainValueError

_TOLERANCE = 1e-6


@dataclass(frozen=True, slots=True)
class BehaviorMix:
    """A probability distribution over BehaviorClass, e.g. 95% normal / 3%
    suspicious / 2% malicious. Validated to sum to 1.0 at construction — a
    generation run with a silently-wrong mix (weights summing to 0.8, say)
    would quietly under-produce events and no one would notice until Module
    M15's distribution check, which is exactly the kind of bug worth catching
    at construction instead.
    """

    weights: dict[BehaviorClass, float] = field(
        default_factory=lambda: {
            BehaviorClass.NORMAL: 0.95,
            BehaviorClass.SUSPICIOUS: 0.03,
            BehaviorClass.MALICIOUS: 0.02,
        }
    )

    def __post_init__(self) -> None:
        if not self.weights:
            raise DomainValueError("BehaviorMix requires at least one weight")
        if any(w < 0 for w in self.weights.values()):
            raise DomainValueError("BehaviorMix weights must be non-negative")
        total = sum(self.weights.values())
        if abs(total - 1.0) > _TOLERANCE:
            raise DomainValueError(f"BehaviorMix weights must sum to 1.0, got {total}")

    def sample(self, rng: random.Random) -> BehaviorClass:
        """Draws one BehaviorClass according to the configured weights. Takes
        an explicit `random.Random` (never the global `random` module) so a
        generation run is reproducible end-to-end from one `--seed` — required
        for debugging "why did the dataset look like that" after the fact.
        """
        classes = list(self.weights.keys())
        weights = list(self.weights.values())
        return rng.choices(classes, weights=weights, k=1)[0]

    @classmethod
    def parse(cls, spec: str) -> BehaviorMix:
        """Parses a CLI-friendly spec like "normal=0.95,suspicious=0.03,malicious=0.02"."""
        weights: dict[BehaviorClass, float] = {}
        for part in spec.split(","):
            part = part.strip()
            if not part:
                continue
            if "=" not in part:
                raise DomainValueError(
                    f"Invalid behavior-mix entry '{part}' — expected 'name=weight'"
                )
            name, raw_weight = part.split("=", 1)
            try:
                behavior_class = BehaviorClass(name.strip().lower())
            except ValueError as exc:
                valid = ", ".join(b.value for b in BehaviorClass)
                raise DomainValueError(
                    f"Unknown behavior class '{name.strip()}' — expected one of: {valid}"
                ) from exc
            try:
                weights[behavior_class] = float(raw_weight.strip())
            except ValueError as exc:
                raise DomainValueError(f"Invalid weight '{raw_weight}' for '{name}'") from exc
        return cls(weights=weights)
