"""Maps SourceType -> SourceGenerator. Empty by construction until Modules
M13/M14 register real generators — looking up an unregistered source raises a
clear, honest error rather than silently falling back to something fake.
"""

from __future__ import annotations

from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.domain.ports import SourceGenerator


class UnregisteredSourceError(LookupError):
    def __init__(self, source_type: SourceType) -> None:
        super().__init__(
            f"No generator registered for source_type={source_type.value!r}. "
            f"Cloud sources (aws_cloudtrail/azure_activity/gcp_audit) land in "
            f"Module M13; host/network sources (windows_event/linux_syslog/"
            f"firewall/vpn/dns) land in Module M14."
        )


class GeneratorRegistry:
    def __init__(self) -> None:
        self._generators: dict[SourceType, SourceGenerator] = {}

    def register(self, source_type: SourceType, generator: SourceGenerator) -> None:
        self._generators[source_type] = generator

    def get(self, source_type: SourceType) -> SourceGenerator:
        try:
            return self._generators[source_type]
        except KeyError as exc:
            raise UnregisteredSourceError(source_type) from exc

    def registered_sources(self) -> list[SourceType]:
        return list(self._generators.keys())
