"""A named, multi-event attack pattern (docs/architecture/03-event-schemas.md
§4's `scenario_id`) — e.g. "credential_stuffing_01" — that Module M13/M14
generators reference when producing a malicious/suspicious event so Module M36
can group correlated events back into one attack story during evaluation.
Framework only: no concrete scenarios are defined until M13/M14 need them.
"""

from __future__ import annotations

from dataclasses import dataclass

from soc_platform.shared_kernel.domain.value_objects import DomainValueError, MitreTechniqueId


@dataclass(frozen=True, slots=True)
class Scenario:
    scenario_id: str
    name: str
    technique_ids: tuple[MitreTechniqueId, ...]
    description: str

    def __post_init__(self) -> None:
        if not self.scenario_id.strip():
            raise DomainValueError("Scenario requires a non-empty scenario_id")
        if not self.technique_ids:
            raise DomainValueError(
                f"Scenario '{self.scenario_id}' requires at least one MITRE technique"
            )
