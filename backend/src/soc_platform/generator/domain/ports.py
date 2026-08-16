"""Ports (Protocols) — the interfaces `application/` depends on instead of any
concrete class, per docs/architecture/02-folder-structure.md §3's dependency
direction rule.

`SourceGenerator` is implemented once per real source (all 8 registered as of
Module M14). `RawEventPublisher` has two implementations in this module:
`infrastructure/kafka_publisher.py` (live demo path) and
`infrastructure/file_publisher.py` (Module M15's bulk dataset generation).
"""

from __future__ import annotations

from typing import Protocol

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.raw_event import RawEvent


class SourceGenerator(Protocol):
    """One implementation per SourceType (M13: AWS/Azure/GCP, M14: Windows/
    Linux/Firewall/VPN/DNS). Each knows how to produce a payload that looks
    like that specific source's native event shape, for a requested behavior
    class.
    """

    def generate(self, behavior_class: BehaviorClass) -> RawEvent: ...


class RawEventPublisher(Protocol):
    """Where a generated RawEvent goes. The only concrete implementation in
    v1 is Kafka (`infrastructure/kafka_publisher.py`), but keeping this as a
    port — not a direct aiokafka dependency in `application/` — is what makes
    the GenerationRunner unit-testable without a live broker (see
    tests/generator/fakes.py).
    """

    async def publish(self, event: RawEvent) -> None: ...
