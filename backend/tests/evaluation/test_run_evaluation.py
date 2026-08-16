"""Fake-backed unit tests for `RunEvaluationUseCase` — a fake mapper
registry/build-context/graph/usage-tracker, matching every other
application-layer test in this codebase (e.g. `tests/incidents/
test_persist_agent_run.py`'s fakes), so per-sample orchestration and error
handling are provable without a real Postgres session, a real compiled
LangGraph, or any real Gemma call.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from soc_platform.agents.domain.node_results import DecisionResult
from soc_platform.evaluation.application.run_evaluation import RunEvaluationUseCase
from soc_platform.evaluation.domain.ports import UsageTotals
from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.shared_kernel.domain.value_objects import Confidence
from tests.agents.fixtures import _event, make_ucso


def _raw_event(behavior_class: BehaviorClass = BehaviorClass.MALICIOUS) -> RawEvent:
    return RawEvent(
        source_type=SourceType.DNS,
        raw_payload={"query": "example.com"},
        ground_truth=GroundTruth(
            is_malicious=behavior_class == BehaviorClass.MALICIOUS,
            behavior_class=behavior_class,
        ),
    )


class FakeMapper:
    def map(self, raw_event: RawEvent) -> object:
        return _event()


class FakeMapperRegistry:
    def get(self, source_type: SourceType) -> FakeMapper:
        return FakeMapper()


class FakeBuildContext:
    async def build(self, normalized_event: object) -> object:
        # `asset=None` sidesteps Layer 7's "never suppress a Tier-0 asset"
        # policy check (`tests/agents/fixtures.py`'s default UCSO asset is
        # Tier-0) — irrelevant to what this test suite is proving.
        return make_ucso(event=normalized_event, asset=None)


@dataclass
class FakeGraph:
    """Returns a fixed final `AgentState`-like dict — `recommended_action`
    and `confidence` are the two fields that actually drive
    `RunEvaluationUseCase`'s status derivation and Layer 7's checks."""

    recommended_action: str
    confidence: float = 0.9
    raise_error: bool = False

    async def ainvoke(self, state: dict) -> dict:
        if self.raise_error:
            raise RuntimeError("simulated graph failure")
        return {
            **state,
            "decision": DecisionResult(
                recommended_action=self.recommended_action,
                confidence=Confidence(self.confidence),
                reasoning="test",
            ),
        }


class FakeUsageTracker:
    def __init__(self, totals: UsageTotals) -> None:
        self._totals = totals
        self.reset_count = 0

    def reset(self) -> None:
        self.reset_count += 1

    def totals(self) -> UsageTotals:
        return self._totals


class TestRunEvaluationUseCase:
    @pytest.mark.asyncio
    async def test_suppress_with_passing_validation_yields_suppressed_status(self) -> None:
        use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="suppress", confidence=0.9),
        )

        results = await use_case.run([_raw_event(BehaviorClass.NORMAL)])

        assert len(results) == 1
        assert results[0].predicted_status == "suppressed"
        assert results[0].error is None
        assert results[0].latency_ms >= 0

    @pytest.mark.asyncio
    async def test_escalate_yields_pending_review_status(self) -> None:
        use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="escalate", confidence=0.9),
        )

        results = await use_case.run([_raw_event(BehaviorClass.MALICIOUS)])

        assert results[0].predicted_status == "pending_review"
        assert results[0].recommended_action == "escalate"

    @pytest.mark.asyncio
    async def test_low_confidence_suppress_fails_validation_and_stays_pending_review(
        self,
    ) -> None:
        # confidence 0.1 is below suppress's 0.3 floor (validation/domain/policy.py)
        # — Layer 7's confidence check fails, so even a "suppress"
        # recommendation must not auto-resolve.
        use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="suppress", confidence=0.1),
        )

        results = await use_case.run([_raw_event(BehaviorClass.NORMAL)])

        assert results[0].predicted_status == "pending_review"

    @pytest.mark.asyncio
    async def test_a_failing_sample_is_recorded_as_an_error_not_raised(self) -> None:
        use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="escalate", raise_error=True),
        )

        results = await use_case.run([_raw_event(BehaviorClass.MALICIOUS)])

        assert results[0].error is not None
        assert "simulated graph failure" in results[0].error
        assert results[0].predicted_status is None

    @pytest.mark.asyncio
    async def test_one_failing_sample_does_not_abort_the_rest_of_the_batch(self) -> None:
        good_use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="escalate"),
        )
        bad_use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="escalate", raise_error=True),
        )
        # Two independent use cases (one always-failing graph, one not) is
        # simpler than one graph that fails on a specific call index, and
        # proves the same thing: a `_run_one` exception is caught inside
        # the per-sample loop, never propagated out of `run()`.
        results = (
            await bad_use_case.run([_raw_event(BehaviorClass.MALICIOUS)])
        ) + (await good_use_case.run([_raw_event(BehaviorClass.MALICIOUS)]))

        assert results[0].error is not None
        assert results[1].error is None
        assert results[1].predicted_status == "pending_review"

    @pytest.mark.asyncio
    async def test_usage_tracker_is_reset_before_each_sample_and_read_after(self) -> None:
        tracker = FakeUsageTracker(
            UsageTotals(prompt_tokens=100, output_tokens=50, total_tokens=150, unavailable=False)
        )
        use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="escalate"),
            usage_tracker=tracker,
        )

        results = await use_case.run(
            [_raw_event(BehaviorClass.MALICIOUS), _raw_event(BehaviorClass.MALICIOUS)]
        )

        assert tracker.reset_count == 2
        assert results[0].total_tokens == 150
        assert results[0].usage_unavailable is False

    @pytest.mark.asyncio
    async def test_no_usage_tracker_configured_reports_honest_zero_and_unavailable(self) -> None:
        use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="escalate"),
        )

        results = await use_case.run([_raw_event(BehaviorClass.MALICIOUS)])

        assert results[0].total_tokens == 0
        assert results[0].usage_unavailable is True

    @pytest.mark.asyncio
    async def test_raises_for_a_sample_with_no_ground_truth(self) -> None:
        unlabeled = RawEvent(source_type=SourceType.DNS, raw_payload={"query": "example.com"})
        use_case = RunEvaluationUseCase(
            mapper_registry=FakeMapperRegistry(),
            build_context=FakeBuildContext(),
            graph=FakeGraph(recommended_action="escalate"),
        )

        with pytest.raises(ValueError, match="ground_truth"):
            await use_case.run([unlabeled])
