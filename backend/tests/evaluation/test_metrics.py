"""Pure unit tests for `compute_summary()` — hand-constructed
`SampleResult`s with an exactly known-correct precision/recall/F1/
suppression-rate answer, per the module's own docstring: this is what
makes the six CLAUDE.md metrics testable without a real pipeline run.
"""

from __future__ import annotations

import uuid

import pytest

from soc_platform.evaluation.domain.metrics import compute_summary
from soc_platform.evaluation.domain.models import SampleResult
from soc_platform.events.domain.behavior_class import BehaviorClass


def _result(
    *,
    behavior_class: BehaviorClass,
    predicted_status: str | None,
    latency_ms: float = 100.0,
    total_tokens: int = 500,
    usage_unavailable: bool = False,
    error: str | None = None,
) -> SampleResult:
    return SampleResult(
        event_id=uuid.uuid4(),
        source_type="dns",
        behavior_class=behavior_class,
        is_malicious=behavior_class == BehaviorClass.MALICIOUS,
        predicted_status=predicted_status,
        recommended_action="escalate" if predicted_status == "pending_review" else "suppress",
        latency_ms=latency_ms,
        prompt_tokens=total_tokens // 2,
        output_tokens=total_tokens // 2,
        total_tokens=total_tokens,
        usage_unavailable=usage_unavailable,
        error=error,
    )


class TestComputeSummary:
    def test_confusion_matrix_and_precision_recall_f1_exact_values(self) -> None:
        results = [
            # True positive: not-normal, not suppressed.
            _result(behavior_class=BehaviorClass.MALICIOUS, predicted_status="pending_review"),
            _result(behavior_class=BehaviorClass.SUSPICIOUS, predicted_status="pending_review"),
            # False negative: not-normal, but suppressed.
            _result(behavior_class=BehaviorClass.MALICIOUS, predicted_status="suppressed"),
            # False positive: normal, but not suppressed.
            _result(behavior_class=BehaviorClass.NORMAL, predicted_status="pending_review"),
            # True negative: normal, suppressed.
            _result(behavior_class=BehaviorClass.NORMAL, predicted_status="suppressed"),
            _result(behavior_class=BehaviorClass.NORMAL, predicted_status="suppressed"),
        ]

        summary = compute_summary(results)

        assert summary.true_positives == 2
        assert summary.false_positives == 1
        assert summary.true_negatives == 2
        assert summary.false_negatives == 1
        # precision = TP / (TP + FP) = 2 / 3
        assert summary.precision == pytest.approx(2 / 3)
        # recall = TP / (TP + FN) = 2 / 3
        assert summary.recall == pytest.approx(2 / 3)
        assert summary.f1 == pytest.approx(2 / 3)
        assert summary.sample_count == 6
        assert summary.error_count == 0

    def test_suppression_rate_is_fraction_of_scored_samples_suppressed(self) -> None:
        results = [
            _result(behavior_class=BehaviorClass.NORMAL, predicted_status="suppressed"),
            _result(behavior_class=BehaviorClass.NORMAL, predicted_status="suppressed"),
            _result(behavior_class=BehaviorClass.NORMAL, predicted_status="suppressed"),
            _result(behavior_class=BehaviorClass.MALICIOUS, predicted_status="pending_review"),
        ]

        summary = compute_summary(results)

        assert summary.suppression_rate == pytest.approx(0.75)

    def test_errored_samples_are_counted_but_excluded_from_the_confusion_matrix(self) -> None:
        results = [
            _result(behavior_class=BehaviorClass.MALICIOUS, predicted_status="pending_review"),
            _result(
                behavior_class=BehaviorClass.MALICIOUS,
                predicted_status=None,
                error="ValueError: boom",
            ),
        ]

        summary = compute_summary(results)

        assert summary.sample_count == 2
        assert summary.error_count == 1
        assert summary.true_positives == 1
        assert summary.false_negatives == 0  # the errored sample isn't scored at all

    def test_precision_and_recall_are_none_when_undefined_not_zero(self) -> None:
        # Nothing predicted positive and nothing actually positive —
        # 0/0 is genuinely undefined, not silently reported as 0.0.
        results = [_result(behavior_class=BehaviorClass.NORMAL, predicted_status="suppressed")]

        summary = compute_summary(results)

        assert summary.precision is None
        assert summary.recall is None
        assert summary.f1 is None

    def test_latency_average_and_p95(self) -> None:
        results = [
            _result(
                behavior_class=BehaviorClass.NORMAL, predicted_status="suppressed", latency_ms=ms
            )
            for ms in [100.0, 200.0, 300.0, 400.0, 500.0]
        ]

        summary = compute_summary(results)

        assert summary.avg_latency_ms == pytest.approx(300.0)
        assert summary.p95_latency_ms == 500.0

    def test_cost_is_real_zero_and_tokens_are_summed(self) -> None:
        results = [
            _result(
                behavior_class=BehaviorClass.NORMAL,
                predicted_status="suppressed",
                total_tokens=500,
            ),
            _result(
                behavior_class=BehaviorClass.NORMAL,
                predicted_status="suppressed",
                total_tokens=300,
            ),
        ]

        summary = compute_summary(results)

        assert summary.total_tokens == 800
        assert summary.total_cost_usd == 0.0

    def test_usage_unavailable_count_reflects_honest_unknown_usage(self) -> None:
        results = [
            _result(behavior_class=BehaviorClass.NORMAL, predicted_status="suppressed"),
            _result(
                behavior_class=BehaviorClass.NORMAL,
                predicted_status="suppressed",
                usage_unavailable=True,
                total_tokens=0,
            ),
        ]

        summary = compute_summary(results)

        assert summary.usage_unavailable_count == 1
