"""Cross-cutting domain value objects, shared by every bounded-context module.

Deliberately framework-free (stdlib only — no pydantic, no SQLAlchemy) per
docs/architecture/02-folder-structure.md §3: this is the one package every other
module's `domain/` layer is allowed to depend on, so it has to hold to the same
"zero framework imports" rule those layers do, not just recommend it.

These are the building blocks behind CLAUDE.md's "every AI decision must carry
confidence, evidence, reason, supporting alerts, retrieved documents, risk score,
recommended action" rule — not a full AgentState (that's Module M24's job), just
the typed pieces every module that touches an AI decision needs to agree on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum


class DomainValueError(ValueError):
    """Raised when a value object is constructed with an invalid value.

    A distinct type (rather than bare ValueError) so callers three layers up
    can catch "a domain invariant was violated" specifically, without also
    catching unrelated ValueErrors from stdlib/library code.
    """


@dataclass(frozen=True, slots=True)
class Confidence:
    """A score in [0.0, 1.0]. Every agent output that claims a confidence level
    (docs/architecture/01-system-architecture.md §3, Layer 6) uses this type
    rather than a bare float, so "is 1.5 a valid confidence" can never even be
    asked — invalid values fail at construction, not at some later comparison.
    """

    value: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.value <= 1.0):
            raise DomainValueError(f"Confidence must be in [0.0, 1.0], got {self.value}")

    @property
    def is_high(self) -> bool:
        """Threshold used by validation (Module M31) to decide whether an
        agent's output can proceed without mandatory human review. The exact
        cutoff is a validation-policy concern, not this value object's — this
        property intentionally stays a simple, documented default (0.75) that
        M31 can override via policy config rather than by changing this type.
        """
        return self.value >= 0.75


class RiskBand(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class RiskScore:
    """A score in [0, 100], with the qualitative band a human actually reads.
    The 0-100 scale (not 0-1) is deliberate: risk scores are analyst-facing
    (dashboard, reports) where a 0-100 scale reads naturally, whereas
    Confidence is model/validation-facing where a 0-1 scale is the norm — using
    two different scales for two different audiences on purpose, not by accident.
    """

    value: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.value <= 100.0):
            raise DomainValueError(f"RiskScore must be in [0, 100], got {self.value}")

    @property
    def band(self) -> RiskBand:
        if self.value >= 80:
            return RiskBand.CRITICAL
        if self.value >= 55:
            return RiskBand.HIGH
        if self.value >= 25:
            return RiskBand.MEDIUM
        return RiskBand.LOW


_MITRE_TECHNIQUE_PATTERN = re.compile(r"^T\d{4}(\.\d{3})?$")


@dataclass(frozen=True, slots=True)
class MitreTechniqueId:
    """A validated MITRE ATT&CK technique ID, e.g. T1078 or T1078.004 (sub-technique).
    Both the Context Engine's preliminary tagging (docs/architecture/03-event-schemas.md §5)
    and the MITRE Mapping Agent (Module M27) produce these — validating the shape
    here means a malformed technique ID (a typo, a hallucinated ID) fails loudly
    at construction rather than silently reaching the MITRE Heatmap dashboard.
    """

    id: str

    def __post_init__(self) -> None:
        if not _MITRE_TECHNIQUE_PATTERN.match(self.id):
            raise DomainValueError(
                f"'{self.id}' is not a valid MITRE technique ID (expected Txxxx or Txxxx.xxx)"
            )


@dataclass(frozen=True, slots=True)
class EntityRef:
    """A typed pointer to an entity in another bounded context (an asset, a user,
    an incident) without depending on that context's full domain model. This is
    what lets, e.g., an Evidence item cite "asset acct-prod-billing" without the
    agents module importing anything from a future incidents/assets module.
    """

    entity_type: str  # "asset" | "user" | "incident" | "observable" | ...
    entity_id: str

    def __post_init__(self) -> None:
        if not self.entity_type or not self.entity_id:
            raise DomainValueError("EntityRef requires both entity_type and entity_id")


@dataclass(frozen=True, slots=True)
class Evidence:
    """One cited fact backing an agent's conclusion. A RiskAssessment or Decision
    (Modules M28-M29) carries a list of these, not a bare prose justification —
    this is the concrete shape behind "every AI recommendation must be auditable"
    (CLAUDE.md).
    """

    description: str
    source: EntityRef | None
    confidence: Confidence

    def __post_init__(self) -> None:
        if not self.description.strip():
            raise DomainValueError("Evidence requires a non-empty description")
