"""`PersistAgentRunUseCase` — runs a compiled LangGraph graph for one UCSO
via `graph.astream(..., stream_mode="updates")` (not `ainvoke`), capturing
a genuine per-node execution trace as it happens rather than
reconstructing one after the fact from the final merged state, then
persists the whole run — `incidents`, `agent_runs`, every real
`agent_run_steps` row, the current `risk_assessments`/`decisions`/`reports`
rows — through `IncidentRepository.create_from_agent_run()` in one
transaction, then runs Layer 7 validation
(`validation.application.ValidateAgentOutputUseCase`) and persists that
too.

**Why `astream`, confirmed empirically, not assumed**: `stream_mode=
"updates"` yields exactly one `{node_name: update_dict}` item per node
completion — including for nodes running in the same LangGraph superstep
(Parser's four parallel children each arrive as their own separate item,
not merged into one) — verified by actually running it against the real
compiled graph before writing this module, the same "confirm the framework
behavior live, don't assume it" discipline this project used for
import-linter's transitive-check behavior back in M21.

**Two real, documented approximations**, not silent gaps:
- `input_snapshot` is the accumulated state *as of the start of this
  node's superstep* — exactly what every node in that superstep actually
  read, since none of them have written yet. Nodes in later supersteps see
  every earlier node's output, matching real LangGraph data flow.
- `started_at`/`completed_at` per step use wall-clock time at the moment
  this use case receives each yielded item, not true internal per-node
  timing (LangGraph's default event stream doesn't expose that without
  additional callback instrumentation — real v2 work, not built here).
- `tokens`/`cost_usd` are `None` for every node in v1: no node's `LlmClient`
  call currently returns token/cost usage back to its caller
  (`GemmaClient.generate()`/`generate_json()` return only the text/JSON
  payload) — a real, deferred gap, matching M4 §3's own note that these
  columns are "null for the 3 stub nodes" and simply extending that to
  "null for every node until usage metadata is threaded through."
"""

from __future__ import annotations

import dataclasses
import json
import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from langgraph.graph.state import CompiledStateGraph

from soc_platform.agents.domain.agent_state import AgentState, initial_state
from soc_platform.context_engine.domain.ucso import UnifiedSecurityContext
from soc_platform.incidents.domain.models import (
    AgentRun,
    AgentRunStep,
    Incident,
    IncidentSummary,
    PersistedDecision,
    PersistedReport,
    PersistedRiskAssessment,
)
from soc_platform.incidents.domain.ports import IncidentEventPublisher, IncidentRepository
from soc_platform.validation.application.validate import ValidateAgentOutputUseCase


def _json_default(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    return str(value)


def _serialize(value: Any) -> Any:
    """Best-effort JSON-safe conversion for one `AgentState` value: the
    `UnifiedSecurityContext`'s own `to_dict()` where present (it already
    matches M3 §5's schema exactly), plain `dataclasses.asdict()` for every
    other node-result dataclass (which recurses into nested `Confidence`/
    `RiskScore`/`Evidence`/etc. value objects automatically), and a final
    `json.dumps`/`loads` round trip to coerce anything still non-primitive
    (enums, UUIDs, datetimes) into a JSONB-safe form.
    """
    def convert(v: Any) -> Any:
        if isinstance(v, UnifiedSecurityContext):
            return v.to_dict()
        if dataclasses.is_dataclass(v) and not isinstance(v, type):
            return dataclasses.asdict(v)
        if isinstance(v, tuple | list):
            return [convert(item) for item in v]
        if isinstance(v, dict):
            return {k: convert(item) for k, item in v.items()}
        return v

    return json.loads(json.dumps(convert(value), default=_json_default))


def _serialize_state(state: dict) -> dict:
    return {key: _serialize(value) for key, value in state.items()}


def _merge_update(accumulated: dict, update: dict) -> dict:
    """Replicates `AgentState`'s two `operator.add` reducers
    (`evidence_log`/`completed_nodes`) manually — `astream` hands back only
    each node's own partial update, not LangGraph's internally-merged
    state, so this use case has to do the same merge LangGraph does
    internally to keep its own running snapshot accurate.
    """
    merged = dict(accumulated)
    for key, value in update.items():
        if key in ("evidence_log", "completed_nodes"):
            merged[key] = merged.get(key, ()) + value
        else:
            merged[key] = value
    return merged


class PersistAgentRunUseCase:
    def __init__(
        self,
        graph: CompiledStateGraph,
        repository: IncidentRepository,
        validator: ValidateAgentOutputUseCase | None = None,
        model_used: str = "gemma-4-26b-a4b-it",
        publisher: IncidentEventPublisher | None = None,
    ) -> None:
        self._graph = graph
        self._repository = repository
        self._validator = validator or ValidateAgentOutputUseCase()
        self._model_used = model_used
        # Optional — `None` is a legitimate "no live dashboard updates
        # wired" configuration (M32), the same optional-dependency pattern
        # every DI'd agent node has used since M25's `llm: LlmClient | None`.
        self._publisher = publisher

    async def run(self, ucso: UnifiedSecurityContext) -> tuple[uuid.UUID, AgentState]:
        incident_id = uuid.uuid4()
        agent_run_id = uuid.uuid4()
        started_at = datetime.now(UTC)

        accumulated: dict = dict(initial_state(ucso))
        steps: list[AgentRunStep] = []
        last_timestamp = started_at

        async for chunk in self._graph.astream(accumulated, stream_mode="updates"):
            (node_name, update), = chunk.items()
            input_snapshot = _serialize_state(accumulated)
            now = datetime.now(UTC)

            evidence_delta = update.get("evidence_log", ())
            confidence = evidence_delta[0].confidence.value if evidence_delta else None
            evidence_payload = tuple(_serialize(e) for e in evidence_delta)

            # Each node writes to a differently-named state key (e.g.
            # "correlation", "mitre_mapping", "decision") — pull whichever
            # key this specific update actually set, excluding the two
            # shared reducer keys every node also writes.
            result_keys = [k for k in update if k not in ("evidence_log", "completed_nodes")]
            node_result = update[result_keys[0]] if result_keys else None
            retrieved_documents = _extract_retrieved_documents(node_result)

            steps.append(
                AgentRunStep(
                    id=uuid.uuid4(),
                    agent_run_id=agent_run_id,
                    node_name=node_name,
                    input_snapshot=input_snapshot,
                    output_snapshot=_serialize_state(update),
                    confidence=confidence,
                    evidence=evidence_payload,
                    retrieved_documents=retrieved_documents,
                    tokens=None,
                    cost_usd=None,
                    started_at=last_timestamp,
                    completed_at=now,
                )
            )
            accumulated = _merge_update(accumulated, update)
            last_timestamp = now

        completed_at = datetime.now(UTC)
        final_state: AgentState = accumulated  # type: ignore[assignment]

        validation = self._validator.validate(incident_id, final_state)

        risk_assessment = final_state.get("risk_assessment")
        decision = final_state.get("decision")
        report = final_state.get("report")
        mitre_mapping = final_state.get("mitre_mapping")
        event = ucso.event

        # Only a validated, unambiguous "suppress" is allowed to close
        # itself out — "escalate"/"auto_remediate_candidate" and any run
        # where a validation check failed (Layer 7's whole purpose:
        # "route to human review regardless of what Decision recommended")
        # all land in the analyst's queue instead.
        status = "pending_review"
        if (
            decision is not None
            and decision.recommended_action == "suppress"
            and validation.all_passed
        ):
            status = "suppressed"

        incident = Incident(
            id=incident_id,
            title=f"{event.category}/{event.class_name} — {event.activity_name}",
            status=status,
            primary_asset_id=ucso.asset.asset_id if ucso.asset else None,
            primary_actor_id=ucso.actor.user_id if ucso.actor else None,
            ucso_snapshot=ucso.to_dict(),
            preliminary_mitre_candidates=ucso.preliminary_mitre_candidates,
            created_at=started_at,
            updated_at=completed_at,
        )
        agent_run = AgentRun(
            id=agent_run_id,
            incident_id=incident_id,
            status="completed",
            model_used=self._model_used,
            total_tokens=0,
            total_cost_usd=0.0,
            started_at=started_at,
            completed_at=completed_at,
        )
        persisted_risk = PersistedRiskAssessment(
            id=uuid.uuid4(),
            incident_id=incident_id,
            rule_component_score=risk_assessment.rule_component_score.value
            if risk_assessment
            else 0.0,
            llm_component_score=(
                risk_assessment.llm_component_score.value
                if risk_assessment and risk_assessment.llm_component_score
                else None
            ),
            final_score=risk_assessment.final_score.value if risk_assessment else 0.0,
            contributing_factors=tuple(
                _serialize(f)
                for f in (risk_assessment.contributing_factors if risk_assessment else ())
            ),
            is_current=True,
            created_at=completed_at,
        )
        persisted_decision = PersistedDecision(
            id=uuid.uuid4(),
            incident_id=incident_id,
            source="agent",
            recommended_action=decision.recommended_action if decision else "suppress",
            confidence=decision.confidence.value if decision else None,
            reasoning=decision.reasoning if decision else "no decision produced",
            is_override=False,
            created_at=completed_at,
        )
        persisted_report = PersistedReport(
            id=uuid.uuid4(),
            incident_id=incident_id,
            agent_run_id=agent_run_id,
            content=_serialize(report) if report else {},
            generated_at=completed_at,
        )

        await self._repository.create_from_agent_run(
            incident, agent_run, tuple(steps), persisted_risk, persisted_decision, persisted_report
        )
        await self._repository.save_validation(validation)

        if self._publisher is not None:
            await self._publisher.publish(
                IncidentSummary(
                    id=incident.id,
                    title=incident.title,
                    status=incident.status,
                    primary_asset_id=incident.primary_asset_id,
                    risk_score=persisted_risk.final_score,
                    recommended_action=persisted_decision.recommended_action,
                    mitre_techniques=mitre_mapping.technique_ids if mitre_mapping else (),
                    created_at=incident.created_at,
                    updated_at=incident.updated_at,
                )
            )

        return incident_id, final_state


def _extract_retrieved_documents(node_result: Any) -> dict:
    for attr in ("retrieved_candidate_ids", "retrieved_playbook_ids"):
        if hasattr(node_result, attr):
            value = getattr(node_result, attr)
            if value:
                return {attr: list(value)}
    return {}
