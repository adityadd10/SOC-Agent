"""Maps SourceType -> SourceMapper. Parallel to
generator/application/registry.py's GeneratorRegistry — same reasoning: an
unregistered source raises a clear, honest error instead of silently
returning nothing.

Deliberately does NOT include a "batteries-included" wiring function here
(unlike generator/interfaces/workers/generator_main.py's build_registry) —
per docs/architecture/02-folder-structure.md §3, application/ never imports
concrete infrastructure classes directly. Assembling a MapperRegistry with
all 8 real mappers registered is the composition root's job, which belongs to
whatever consumes this pipeline live — Module M17's Kafka consumer
entrypoint, not this module.
"""

from __future__ import annotations

from soc_platform.events.domain.source_type import SourceType
from soc_platform.normalization.domain.ports import SourceMapper


class UnregisteredMapperError(LookupError):
    def __init__(self, source_type: SourceType) -> None:
        super().__init__(f"No OCSF mapper registered for source_type={source_type.value!r}.")


class MapperRegistry:
    def __init__(self) -> None:
        self._mappers: dict[SourceType, SourceMapper] = {}

    def register(self, source_type: SourceType, mapper: SourceMapper) -> None:
        self._mappers[source_type] = mapper

    def get(self, source_type: SourceType) -> SourceMapper:
        try:
            return self._mappers[source_type]
        except KeyError as exc:
            raise UnregisteredMapperError(source_type) from exc

    def registered_sources(self) -> list[SourceType]:
        return list(self._mappers.keys())
