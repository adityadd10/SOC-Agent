"""The generation use case: given a SourceGenerator and a RawEventPublisher
(both ports, never concrete classes — see domain/ports.py), produce `count`
events sampled from a BehaviorMix and publish each one. This is what Module
M15's bulk run (100k+ events) ultimately just calls in a loop per source.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.generator.domain.behavior_mix import BehaviorMix
from soc_platform.generator.domain.ports import RawEventPublisher, SourceGenerator


@dataclass(frozen=True, slots=True)
class GenerationResult:
    total: int
    by_behavior_class: dict[BehaviorClass, int]


class GenerationRunner:
    def __init__(
        self,
        generator: SourceGenerator,
        publisher: RawEventPublisher,
        behavior_mix: BehaviorMix,
        seed: int | None = None,
    ) -> None:
        self._generator = generator
        self._publisher = publisher
        self._behavior_mix = behavior_mix
        # An explicit Random instance, not the `random` module-level functions
        # — required for a run to be reproducible end-to-end from one seed
        # (BehaviorMix.sample's docstring explains why this matters).
        self._rng = random.Random(seed)

    async def run(self, count: int) -> GenerationResult:
        if count < 1:
            raise ValueError(f"count must be >= 1, got {count}")

        counts: dict[BehaviorClass, int] = dict.fromkeys(BehaviorClass, 0)
        for _ in range(count):
            behavior_class = self._behavior_mix.sample(self._rng)
            event = self._generator.generate(behavior_class)
            await self._publisher.publish(event)
            counts[behavior_class] += 1

        return GenerationResult(total=count, by_behavior_class=counts)
