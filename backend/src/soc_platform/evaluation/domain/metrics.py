"""Pure aggregation: a list of real per-sample `SampleResult`s in,
one `EvaluationSummary` out. No I/O, no randomness — the entire reason
this is split out of `application/run_evaluation.py`'s orchestration is
so the six CLAUDE.md metrics (precision/recall/F1/suppression/latency/
cost) can be unit-tested against hand-constructed samples with an exactly
known-correct answer, not just "the harness ran and printed something."
"""

from __future__ import annotations

from soc_platform.evaluation.domain.models import EvaluationSummary, SampleResult


def compute_summary(results: list[SampleResult]) -> EvaluationSummary:
    scored = [r for r in results if r.error is None]
    errored = [r for r in results if r.error is not None]

    true_positives = sum(1 for r in scored if r.actual_positive and r.predicted_positive)
    false_positives = sum(1 for r in scored if not r.actual_positive and r.predicted_positive)
    true_negatives = sum(1 for r in scored if not r.actual_positive and not r.predicted_positive)
    false_negatives = sum(1 for r in scored if r.actual_positive and not r.predicted_positive)

    precision = (
        true_positives / (true_positives + false_positives)
        if (true_positives + false_positives) > 0
        else None
    )
    recall = (
        true_positives / (true_positives + false_negatives)
        if (true_positives + false_negatives) > 0
        else None
    )
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and (precision + recall) > 0
        else None
    )

    suppressed_count = sum(1 for r in scored if r.predicted_status == "suppressed")
    suppression_rate = suppressed_count / len(scored) if scored else 0.0

    latencies = sorted(r.latency_ms for r in scored)
    avg_latency_ms = sum(latencies) / len(latencies) if latencies else 0.0
    p95_latency_ms = (
        latencies[min(int(len(latencies) * 0.95), len(latencies) - 1)] if latencies else 0.0
    )

    total_tokens = sum(r.total_tokens for r in results)
    # Gemma via Google AI Studio has no paid tier at all for this model
    # family (confirmed live: `client.models.list()` in M25, and Google's
    # own published pricing has no per-token rate for Gemma models served
    # through this API) — `total_cost_usd` is a real $0.00, not a
    # placeholder standing in for a rate this project chose not to compute.
    total_cost_usd = 0.0
    usage_unavailable_count = sum(1 for r in results if r.usage_unavailable)

    by_behavior_class: dict[str, int] = {}
    for r in results:
        by_behavior_class[r.behavior_class.value] = by_behavior_class.get(
            r.behavior_class.value, 0
        ) + 1

    recommended_action_counts: dict[str, int] = {}
    for r in scored:
        key = r.recommended_action or "none"
        recommended_action_counts[key] = recommended_action_counts.get(key, 0) + 1

    return EvaluationSummary(
        sample_count=len(results),
        error_count=len(errored),
        true_positives=true_positives,
        false_positives=false_positives,
        true_negatives=true_negatives,
        false_negatives=false_negatives,
        precision=precision,
        recall=recall,
        f1=f1,
        suppression_rate=suppression_rate,
        avg_latency_ms=avg_latency_ms,
        p95_latency_ms=p95_latency_ms,
        total_tokens=total_tokens,
        total_cost_usd=total_cost_usd,
        usage_unavailable_count=usage_unavailable_count,
        by_behavior_class=by_behavior_class,
        recommended_action_counts=recommended_action_counts,
    )
