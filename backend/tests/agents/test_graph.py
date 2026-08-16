"""Proves the actual graph topology, not just each node in isolation: a
real `compile_graph()` invoked end to end through LangGraph's own runtime,
against a real `AgentState` — this is what makes Module M24's "all 9 nodes
wired" claim a tested fact rather than a description of files that happen
to exist.
"""

from __future__ import annotations

from soc_platform.agents.application.graph import compile_graph
from soc_platform.agents.domain.agent_state import initial_state
from tests.agents.fixtures import make_ucso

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


class TestCompiledGraph:
    async def test_runs_every_node_exactly_once_and_reaches_report(self) -> None:
        graph = compile_graph()

        final_state = await graph.ainvoke(initial_state(make_ucso()))

        assert set(final_state["completed_nodes"]) == _ALL_NODE_NAMES
        assert len(final_state["completed_nodes"]) == len(_ALL_NODE_NAMES)  # no duplicates
        assert final_state["report"] is not None
        # One evidence item per node except Report (which doesn't add one) —
        # proves the append-only reducer genuinely concatenated across every
        # fan-out/fan-in branch instead of the last writer clobbering the rest.
        assert len(final_state["evidence_log"]) == len(_ALL_NODE_NAMES) - 1

    async def test_report_reflects_the_actual_risk_and_decision_computed_upstream(self) -> None:
        graph = compile_graph()
        # A UCSO shaped to land in the "escalate" band: critical severity +
        # known-malicious TI + anomalous geo + a tier0 asset.
        from soc_platform.events.domain.normalized_event import Severity

        high_risk_ucso = make_ucso(
            known_malicious=True, is_anomalous_location=True, severity=Severity.CRITICAL
        )

        final_state = await graph.ainvoke(initial_state(high_risk_ucso))

        assert final_state["decision"].recommended_action == "escalate"
        assert final_state["report"].recommended_action == "escalate"
        assert (
            final_state["report"].risk_score.value
            == final_state["risk_assessment"].final_score.value
        )

    async def test_runs_cleanly_on_a_sparsely_enriched_ucso(self) -> None:
        """No asset, no actor, no MITRE candidates — the honest "we couldn't
        resolve much" case (docs/architecture/03-event-schemas.md §5's
        "unknown assets are inherently higher-attention" note). The graph
        must still complete, not error out on missing enrichment.
        """
        graph = compile_graph()
        sparse_ucso = make_ucso(asset=None, actor=None, preliminary_mitre_candidates=())

        final_state = await graph.ainvoke(initial_state(sparse_ucso))

        assert final_state["report"] is not None
        assert set(final_state["completed_nodes"]) == _ALL_NODE_NAMES
