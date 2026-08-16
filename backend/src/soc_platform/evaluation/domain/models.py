"""Framework-free domain models for the `evaluation` bounded context —
Module M36's "Metrics harness" (CLAUDE.md's v1 scope line: "Evaluation
harness runs against a labeled subset, not the full 100k"). This is the
one bounded context permitted to read `RawEvent.ground_truth`
(`events/domain/ground_truth.py`'s own access-rule docstring names this
module by number), since scoring predictions against known-correct labels
is the entire point of an evaluation harness — every other module treats
ground truth as something that does not exist.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from soc_platform.events.domain.behavior_class import BehaviorClass


@dataclass(frozen=True, slots=True)
class SampleResult:
    """One labeled event, run through the real pipeline once, and scored
    against its own real ground truth. `predicted_status` is exactly the
    `"suppressed" | "pending_review"` value
    `PersistAgentRunUseCase` would have derived (same rule, deliberately
    duplicated rather than imported — see `run_evaluation.py`'s module
    docstring for why). `error` is set instead of the above three when the
    run itself failed (a real, honestly-counted outcome, not silently
    dropped from the sample set and not allowed to abort the whole batch).
    """

    event_id: uuid.UUID
    source_type: str
    behavior_class: BehaviorClass
    is_malicious: bool
    predicted_status: str | None
    recommended_action: str | None
    latency_ms: float
    prompt_tokens: int
    output_tokens: int
    total_tokens: int
    usage_unavailable: bool
    error: str | None = None

    @property
    def actual_positive(self) -> bool:
        """"Positive" = ground truth says this event is not purely
        normal — `suspicious` and `malicious` are both real signal a SOC
        analyst would want surfaced, per `BehaviorMix`'s own three-way
        split (`generator/domain/behavior_mix.py`)."""
        return self.behavior_class != BehaviorClass.NORMAL

    @property
    def predicted_positive(self) -> bool | None:
        """"Positive" = the platform did *not* suppress this event —
        `None` (not counted either way) for a sample that errored before
        producing a real prediction."""
        if self.predicted_status is None:
            return None
        return self.predicted_status != "suppressed"


@dataclass(frozen=True, slots=True)
class EvaluationSummary:
    """The exact six metrics CLAUDE.md's v1 scope line names — precision/
    recall/F1/suppression rate/latency/cost — plus the confusion-matrix
    counts precision/recall are computed from (shown, not hidden, so the
    numbers are auditable rather than a black-box score) and the sample
    counts by behavior class so a reader can see what the metrics are
    actually being computed over.
    """

    sample_count: int
    error_count: int
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int
    precision: float | None
    recall: float | None
    f1: float | None
    suppression_rate: float
    avg_latency_ms: float
    p95_latency_ms: float
    total_tokens: int
    total_cost_usd: float
    usage_unavailable_count: int
    by_behavior_class: dict[str, int] = field(default_factory=dict)
    recommended_action_counts: dict[str, int] = field(default_factory=dict)
