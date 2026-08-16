"""The `_synthetic_ground_truth` object, exactly as specified in
docs/architecture/03-event-schemas.md §4 — including the access rule: this
field is written here (by the generator) and read only by the Module M36
evaluation harness. No other module may read it; see that doc section for why.
"""

from __future__ import annotations

from dataclasses import dataclass

from soc_platform.events.domain.behavior_class import BehaviorClass


@dataclass(frozen=True, slots=True)
class GroundTruth:
    is_malicious: bool
    behavior_class: BehaviorClass
    attack_technique: str | None = None
    scenario_id: str | None = None

    def to_payload(self) -> dict:
        """Serializes to the exact `_synthetic_ground_truth` shape from
        docs/architecture/03-event-schemas.md §4 — underscore-prefixed field
        names so it's unmistakably not part of the real event contract when a
        human or another module happens to look at a raw message.
        """
        return {
            "is_malicious": self.is_malicious,
            "attack_technique": self.attack_technique,
            "scenario_id": self.scenario_id,
            "behavior_class": self.behavior_class.value,
        }

    @classmethod
    def from_payload(cls, payload: dict) -> GroundTruth:
        """Inverse of `to_payload()` — reconstructs a `GroundTruth` from the
        `_synthetic_ground_truth` object exactly as it comes back off Kafka
        (Module M17's consumer). Only the generator's own re-publish path and
        the M17 normalization consumer ever call this; nothing else is meant
        to reconstruct ground truth from the wire (see this module's own
        access-rule docstring).
        """
        return cls(
            is_malicious=payload["is_malicious"],
            behavior_class=BehaviorClass(payload["behavior_class"]),
            attack_technique=payload.get("attack_technique"),
            scenario_id=payload.get("scenario_id"),
        )
