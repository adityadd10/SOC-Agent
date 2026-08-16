"""Unit tests for `PersistAgentRunUseCase` — exercised against the real
compiled graph (`llm=None`, `memory=None`, so every node runs in M24's
structural-only mode, no live infra needed) and a `FakeIncidentRepository`,
proving the real `astream`-based per-node capture and JSON serialization
logic without needing Postgres.
"""

from __future__ import annotations

import json
import uuid

from soc_platform.agents.application.graph import compile_graph
from soc_platform.context_engine.domain.ucso import UnifiedSecurityContext
from soc_platform.events.domain.normalized_event import Severity
from soc_platform.incidents.application.persist_agent_run import PersistAgentRunUseCase
from tests.agents.fixtures import make_ucso
from tests.incidents.fakes import FakeIncidentEventPublisher, FakeIncidentRepository

_ALL_NODE_NAMES = {
    "parser",
    "correlation",
    "mitre_mapping",
    "threat_intel",
    "investigation",
    "risk_assessment",
    "decision",
    "explanation",
    "report",
}


async def _persist(ucso: UnifiedSecurityContext) -> tuple[FakeIncidentRepository, uuid.UUID]:
    repo = FakeIncidentRepository()
    use_case = PersistAgentRunUseCase(graph=compile_graph(), repository=repo)
    incident_id, _final_state = await use_case.run(ucso)
    return repo, incident_id


class TestPersistAgentRunUseCase:
    async def test_persists_one_incident_with_a_full_nine_step_trace(self) -> None:
        repo, incident_id = await _persist(make_ucso())

        assert len(repo.created) == 1
        incident, agent_run, steps, risk, decision, report = repo.created[0]
        assert incident.id == incident_id
        assert agent_run.incident_id == incident_id
        assert {s.node_name for s in steps} == _ALL_NODE_NAMES
        assert len(steps) == 9  # no duplicates, matching test_graph.py's own guarantee
        assert risk.incident_id == incident_id
        assert decision.incident_id == incident_id
        assert report.incident_id == incident_id

    async def test_ucso_snapshot_is_json_serializable_and_matches_the_real_asset(self) -> None:
        repo, _ = await _persist(make_ucso())
        incident = repo.created[0][0]

        json.dumps(incident.ucso_snapshot)  # must not raise
        assert incident.ucso_snapshot["asset"]["asset_id"] == "prod-db-01.corp.local"
        assert incident.primary_asset_id == "prod-db-01.corp.local"

    async def test_agent_run_step_snapshots_are_json_serializable(self) -> None:
        repo, _ = await _persist(make_ucso())
        for step in repo.created[0][2]:
            json.dumps(step.input_snapshot)
            json.dumps(step.output_snapshot)
            json.dumps(step.evidence)

    async def test_later_nodes_see_more_accumulated_input_than_earlier_ones(self) -> None:
        repo, _ = await _persist(make_ucso())
        steps_by_name = {s.node_name: s for s in repo.created[0][2]}

        # Report is the terminal node — its input snapshot must already
        # contain Parser's output (it ran many supersteps earlier).
        assert steps_by_name["report"].input_snapshot.get("parsed") is not None
        # Parser is the entry node — nothing has run yet when it starts.
        assert steps_by_name["parser"].input_snapshot.get("parsed") is None

    async def test_suppress_with_passing_validation_is_auto_resolved(self) -> None:
        # Informational severity, no asset criticality issue, no known-bad
        # signal — the real graph should recommend suppress and pass
        # every Layer 7 check.
        ucso = make_ucso(
            severity=Severity.INFORMATIONAL,
            known_malicious=False,
            is_anomalous_location=False,
            asset=None,
        )
        repo, _ = await _persist(ucso)

        incident = repo.created[0][0]
        decision = repo.created[0][4]
        assert decision.recommended_action == "suppress"
        assert incident.status == "suppressed"

    async def test_high_risk_event_is_routed_to_pending_review(self) -> None:
        ucso = make_ucso(
            known_malicious=True, is_anomalous_location=True, severity=Severity.CRITICAL
        )
        repo, _ = await _persist(ucso)

        incident = repo.created[0][0]
        assert incident.status == "pending_review"

    async def test_validation_is_saved_for_the_same_incident(self) -> None:
        repo, incident_id = await _persist(make_ucso())
        assert len(repo.validations) == 1
        assert repo.validations[0].incident_id == incident_id

    async def test_publishes_a_summary_when_a_publisher_is_configured(self) -> None:
        repo = FakeIncidentRepository()
        publisher = FakeIncidentEventPublisher()
        use_case = PersistAgentRunUseCase(
            graph=compile_graph(), repository=repo, publisher=publisher
        )

        incident_id, _final_state = await use_case.run(make_ucso())

        assert len(publisher.published) == 1
        assert publisher.published[0].id == incident_id

    async def test_no_publish_when_no_publisher_is_configured(self) -> None:
        repo, _ = await _persist(make_ucso())
        # `_persist()` never passes a publisher — this just documents that
        # the run above genuinely didn't require one to succeed.
        assert len(repo.created) == 1
