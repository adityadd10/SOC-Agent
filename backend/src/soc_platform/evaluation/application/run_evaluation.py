"""`RunEvaluationUseCase` — runs each labeled sample through the *real*
production pipeline (map -> build context -> compiled LangGraph -> Layer 7
validation) exactly once, scoring the result against that sample's own
real `ground_truth` (`events/domain/ground_truth.py` names this module as
the one place allowed to read it). Deliberately reuses the same
dependencies the real pipeline uses — `MapperRegistry`, `BuildContextUseCase`,
a `compile_graph()`-produced `CompiledStateGraph`, `ValidateAgentOutputUseCase`
— rather than a separate "evaluation-only" reimplementation, so a passing
evaluation run is evidence about the real pipeline's real behavior, not
about a parallel copy of it that could silently drift.

**One deliberate, documented duplication**: the `"suppressed" |
"pending_review"` status-derivation rule is copied from
`incidents/application/persist_agent_run.py` rather than imported, because
this use case never persists anything (no `incidents` row exists for a
synthetic evaluation sample — writing one would pollute the real dashboard
views' data with 24+ synthetic "incidents" no analyst asked for) and
extracting a shared helper for four lines of logic used by exactly two
call sites isn't worth the indirection. If that rule ever changes, this
copy needs updating too — noted here so it isn't missed.
"""

from __future__ import annotations

import time
import uuid

from langgraph.graph.state import CompiledStateGraph

from soc_platform.agents.domain.agent_state import initial_state
from soc_platform.context_engine.application.build_context import BuildContextUseCase
from soc_platform.evaluation.domain.models import SampleResult
from soc_platform.evaluation.domain.ports import UsageTracker
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.normalization.application.registry import MapperRegistry
from soc_platform.validation.application.validate import ValidateAgentOutputUseCase


class RunEvaluationUseCase:
    def __init__(
        self,
        mapper_registry: MapperRegistry,
        build_context: BuildContextUseCase,
        graph: CompiledStateGraph,
        validator: ValidateAgentOutputUseCase | None = None,
        usage_tracker: UsageTracker | None = None,
    ) -> None:
        self._mappers = mapper_registry
        self._build_context = build_context
        self._graph = graph
        self._validator = validator or ValidateAgentOutputUseCase()
        # Optional — a caller with no `LlmClient` configured (structural-
        # only mode, same as every demo script) has nothing to track.
        self._usage_tracker = usage_tracker

    async def run(self, samples: list[RawEvent]) -> list[SampleResult]:
        return [await self._run_one(sample) for sample in samples]

    async def _run_one(self, raw_event: RawEvent) -> SampleResult:
        ground_truth = raw_event.ground_truth
        if ground_truth is None:
            raise ValueError(
                f"RawEvent {raw_event.event_id} has no ground_truth — "
                "RunEvaluationUseCase requires a labeled sample."
            )

        if self._usage_tracker is not None:
            self._usage_tracker.reset()
        started = time.monotonic()

        try:
            mapper = self._mappers.get(raw_event.source_type)
            normalized_event = mapper.map(raw_event)
            ucso = await self._build_context.build(normalized_event)
            final_state = await self._graph.ainvoke(initial_state(ucso))

            decision = final_state.get("decision")
            validation = self._validator.validate(uuid.uuid4(), final_state)

            # Same rule as `persist_agent_run.py`'s own — see module
            # docstring for why this is a deliberate duplication, not an
            # accidental drift risk.
            status = "pending_review"
            if (
                decision is not None
                and decision.recommended_action == "suppress"
                and validation.all_passed
            ):
                status = "suppressed"

            latency_ms = (time.monotonic() - started) * 1000
            usage = (
                self._usage_tracker.totals()
                if self._usage_tracker is not None
                else None
            )

            return SampleResult(
                event_id=raw_event.event_id,
                source_type=raw_event.source_type.value,
                behavior_class=ground_truth.behavior_class,
                is_malicious=ground_truth.is_malicious,
                predicted_status=status,
                recommended_action=decision.recommended_action if decision else None,
                latency_ms=latency_ms,
                prompt_tokens=usage.prompt_tokens if usage else 0,
                output_tokens=usage.output_tokens if usage else 0,
                total_tokens=usage.total_tokens if usage else 0,
                usage_unavailable=usage.unavailable if usage else True,
            )
        except Exception as exc:  # noqa: BLE001 — one bad sample must not abort the batch
            latency_ms = (time.monotonic() - started) * 1000
            return SampleResult(
                event_id=raw_event.event_id,
                source_type=raw_event.source_type.value,
                behavior_class=ground_truth.behavior_class,
                is_malicious=ground_truth.is_malicious,
                predicted_status=None,
                recommended_action=None,
                latency_ms=latency_ms,
                prompt_tokens=0,
                output_tokens=0,
                total_tokens=0,
                usage_unavailable=True,
                error=f"{type(exc).__name__}: {exc}",
            )
