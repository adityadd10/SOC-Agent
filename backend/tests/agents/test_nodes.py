"""One test class per node — pure unit tests, no LangGraph involved (that's
`test_graph.py`'s job), exercising each `run(state) -> dict` function
directly against a hand-built `AgentState`.
"""

from __future__ import annotations

from datetime import UTC, datetime

from soc_platform.agents.application.nodes import (
    correlation,
    decision,
    explanation,
    investigation,
    mitre_mapping,
    parser,
    report,
    risk_assessment,
    threat_intel,
)
from soc_platform.agents.domain.agent_state import initial_state
from soc_platform.agents.domain.node_results import (
    ContributingFactor,
    CorrelationResult,
    DecisionResult,
    ExplanationResult,
    MitreMappingResult,
    RiskAssessmentResult,
)
from soc_platform.agents.domain.ports import LlmResponseError
from soc_platform.events.domain.normalized_event import Observable, Severity
from soc_platform.knowledge.domain.retrieval_models import (
    BlastRadiusNode,
    CampaignMatch,
    RetrievedDocument,
)
from soc_platform.shared_kernel.domain.value_objects import Confidence, RiskScore
from tests.agents.fakes import FakeLlmClient, FakeMemoryManager
from tests.agents.fixtures import _event, make_ucso


class TestParserNode:
    async def test_extracts_asset_actor_and_observable_entities(self) -> None:
        state = initial_state(make_ucso())

        result = await parser.run(state)

        parsed = result["parsed"]
        entity_types = {e.entity_type for e in parsed.entities}
        assert "asset" in entity_types
        assert "user" in entity_types
        assert parsed.candidate_alert_type == state["ucso"].event.activity_name
        assert result["completed_nodes"] == ("parser",)
        assert len(result["evidence_log"]) == 1

    async def test_omits_asset_and_actor_entities_when_unresolved(self) -> None:
        state = initial_state(make_ucso(asset=None, actor=None))

        result = await parser.run(state)

        entity_types = {e.entity_type for e in result["parsed"].entities}
        assert "asset" not in entity_types
        assert "user" not in entity_types

    async def test_no_llm_configured_leaves_narrative_none(self) -> None:
        result = await parser.run(initial_state(make_ucso()), llm=None)
        assert result["parsed"].narrative is None
        assert result["evidence_log"][0].confidence.value == 1.0

    async def test_llm_narrative_and_extra_entities_are_added(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={
                "narrative": "A login attempt failed from an unusual host.",
                "entities": [{"type": "host", "value": "WIN-DESKTOP-07"}],
            }
        )
        state = initial_state(make_ucso())

        result = await parser.run(state, llm=fake_llm)

        parsed = result["parsed"]
        assert parsed.narrative == "A login attempt failed from an unusual host."
        assert any(
            e.entity_type == "host" and e.entity_id == "WIN-DESKTOP-07" for e in parsed.entities
        )
        # Structural entities are still present — LLM output is additive.
        assert any(e.entity_type == "asset" for e in parsed.entities)
        assert len(fake_llm.calls) == 1
        assert result["evidence_log"][0].confidence.value == 0.7

    async def test_llm_entities_never_replace_structural_entities(self) -> None:
        # Even if the model claims something contradictory, structural
        # extraction is never dropped — the LLM can only add.
        fake_llm = FakeLlmClient(json_response={"narrative": "x", "entities": []})
        state = initial_state(make_ucso())

        result = await parser.run(state, llm=fake_llm)

        entity_types = {e.entity_type for e in result["parsed"].entities}
        assert "asset" in entity_types
        assert "user" in entity_types

    async def test_llm_call_failure_falls_back_gracefully(self) -> None:
        fake_llm = FakeLlmClient(raise_error=TimeoutError("simulated network timeout"))
        state = initial_state(make_ucso())

        result = await parser.run(state, llm=fake_llm)

        parsed = result["parsed"]
        assert parsed.narrative is None
        entity_types = {e.entity_type for e in parsed.entities}
        assert "asset" in entity_types  # structural extraction still ran
        assert result["evidence_log"][0].confidence.value == 0.5

    async def test_malformed_llm_response_falls_back_gracefully(self) -> None:
        fake_llm = FakeLlmClient(raise_error=LlmResponseError("not JSON"))
        state = initial_state(make_ucso())

        result = await parser.run(state, llm=fake_llm)

        assert result["parsed"].narrative is None
        assert "LLM response unparseable" in result["evidence_log"][0].description

    async def test_llm_entities_missing_value_are_skipped_not_crashed(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={"narrative": "x", "entities": [{"type": "host"}, "not-a-dict"]}
        )
        state = initial_state(make_ucso())

        result = await parser.run(state, llm=fake_llm)

        # Neither malformed entity crashes the node; structural entities
        # still come through untouched.
        entity_types = {e.entity_type for e in result["parsed"].entities}
        assert "asset" in entity_types

    async def test_make_run_closure_wires_the_llm_through(self) -> None:
        fake_llm = FakeLlmClient(json_response={"narrative": "closure works", "entities": []})
        node_fn = parser.make_run(fake_llm)

        result = await node_fn(initial_state(make_ucso()))

        assert result["parsed"].narrative == "closure works"


class TestCorrelationNode:
    async def test_reports_the_ucso_historical_context(self) -> None:
        state = initial_state(make_ucso(similar_event_count_24h=3))

        result = await correlation.run(state)

        assert result["correlation"].related_event_count == 3
        assert result["completed_nodes"] == ("correlation",)

    async def test_no_memory_manager_leaves_graph_fields_empty(self) -> None:
        result = await correlation.run(initial_state(make_ucso()), memory=None)

        correlation_result = result["correlation"]
        assert correlation_result.blast_radius == ()
        assert correlation_result.campaign_matches == ()
        assert result["evidence_log"][0].confidence.value == 0.4

    async def test_queries_blast_radius_for_the_resolved_asset(self) -> None:
        node = BlastRadiusNode(label="User", key="u-123")
        fake_memory = FakeMemoryManager(
            blast_radius_by_asset={"prod-db-01.corp.local": (node,)}
        )
        state = initial_state(make_ucso())  # fixtures' default asset id

        result = await correlation.run(state, memory=fake_memory)

        assert result["correlation"].blast_radius == (node,)
        assert fake_memory.blast_radius_calls == ["prod-db-01.corp.local"]

    async def test_skips_blast_radius_when_asset_unresolved(self) -> None:
        fake_memory = FakeMemoryManager()
        state = initial_state(make_ucso(asset=None))

        await correlation.run(state, memory=fake_memory)

        assert fake_memory.blast_radius_calls == []

    async def test_queries_campaign_by_observable_only_for_network_types(self) -> None:
        event = _event(
            observables=(
                Observable(type="ip", value="203.0.113.5"),
                Observable(type="domain", value="evil.example"),
                Observable(type="username", value="j.alvarez"),
            )
        )
        fake_memory = FakeMemoryManager()
        state = initial_state(make_ucso(event=event))

        await correlation.run(state, memory=fake_memory)

        assert set(fake_memory.campaign_calls) == {
            ("ip", "203.0.113.5"),
            ("domain", "evil.example"),
        }

    async def test_reports_real_campaign_matches(self) -> None:
        match = CampaignMatch(
            incident_id="inc-1", risk_score=75.0, created_at=datetime.now(UTC)
        )
        event = _event(observables=(Observable(type="ip", value="203.0.113.5"),))
        fake_memory = FakeMemoryManager(
            campaign_matches_by_observable={("ip", "203.0.113.5"): (match,)}
        )
        state = initial_state(make_ucso(event=event))

        result = await correlation.run(state, memory=fake_memory)

        assert result["correlation"].campaign_matches == (match,)

    async def test_make_run_closure_wires_the_memory_manager_through(self) -> None:
        fake_memory = FakeMemoryManager(
            blast_radius_by_asset={"prod-db-01.corp.local": (BlastRadiusNode("User", "u-1"),)}
        )
        node_fn = correlation.make_run(fake_memory)

        result = await node_fn(initial_state(make_ucso()))

        assert len(result["correlation"].blast_radius) == 1


class TestMitreMappingNode:
    async def test_passes_preliminary_candidates_through_with_no_dependencies(self) -> None:
        state = initial_state(make_ucso(preliminary_mitre_candidates=("T1078", "T1110")))

        result = await mitre_mapping.run(state)

        assert result["mitre_mapping"].technique_ids == ("T1078", "T1110")
        assert result["mitre_mapping"].confidence.value > 0
        assert result["mitre_mapping"].retrieved_candidate_ids == ()

    async def test_zero_confidence_when_no_candidates_anywhere(self) -> None:
        state = initial_state(make_ucso(preliminary_mitre_candidates=()))

        result = await mitre_mapping.run(state)

        assert result["mitre_mapping"].confidence.value == 0.0
        assert result["mitre_mapping"].technique_ids == ()

    async def test_retrieval_widens_the_candidate_pool_without_an_llm(self) -> None:
        fake_memory = FakeMemoryManager(
            retrieve_results=(
                RetrievedDocument(
                    text="Brute Force",
                    score=0.8,
                    payload={"doc_id": "T1110", "title": "T1110 — Brute Force", "chunk_text": "x"},
                    source_ref="T1110",
                ),
            )
        )
        state = initial_state(make_ucso(preliminary_mitre_candidates=("T1078",)))

        result = await mitre_mapping.run(state, memory=fake_memory)

        mitre = result["mitre_mapping"]
        assert set(mitre.technique_ids) == {"T1078", "T1110"}
        assert mitre.retrieved_candidate_ids == ("T1110",)
        assert fake_memory.retrieve_calls[0][1] == "knowledge_docs"
        assert fake_memory.retrieve_calls[0][2] == {"doc_type": "mitre_technique"}

    async def test_llm_selects_a_subset_of_the_candidate_pool(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={
                "selected": [{"technique_id": "T1078", "reasoning": "matches the narrative"}]
            }
        )
        state = initial_state(make_ucso(preliminary_mitre_candidates=("T1078", "T1110")))

        result = await mitre_mapping.run(state, llm=fake_llm)

        assert result["mitre_mapping"].technique_ids == ("T1078",)
        assert result["mitre_mapping"].confidence.value == 0.75

    async def test_llm_hallucinated_ids_outside_the_pool_are_dropped_not_trusted(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={
                "selected": [
                    {"technique_id": "T1078", "reasoning": "real candidate"},
                    {"technique_id": "T9999", "reasoning": "hallucinated, not in the pool"},
                ]
            }
        )
        state = initial_state(make_ucso(preliminary_mitre_candidates=("T1078",)))

        result = await mitre_mapping.run(state, llm=fake_llm)

        assert result["mitre_mapping"].technique_ids == ("T1078",)
        assert "T9999" not in result["mitre_mapping"].technique_ids

    async def test_llm_call_failure_falls_back_to_the_unranked_pool(self) -> None:
        fake_llm = FakeLlmClient(raise_error=TimeoutError("simulated"))
        state = initial_state(make_ucso(preliminary_mitre_candidates=("T1078", "T1110")))

        result = await mitre_mapping.run(state, llm=fake_llm)

        assert set(result["mitre_mapping"].technique_ids) == {"T1078", "T1110"}
        assert result["mitre_mapping"].confidence.value == 0.5

    async def test_malformed_llm_response_falls_back_to_the_unranked_pool(self) -> None:
        fake_llm = FakeLlmClient(raise_error=LlmResponseError("not JSON"))
        state = initial_state(make_ucso(preliminary_mitre_candidates=("T1078",)))

        result = await mitre_mapping.run(state, llm=fake_llm)

        assert result["mitre_mapping"].technique_ids == ("T1078",)
        assert result["mitre_mapping"].confidence.value == 0.5

    async def test_no_llm_call_when_candidate_pool_is_empty(self) -> None:
        fake_llm = FakeLlmClient(json_response={"selected": []})
        state = initial_state(make_ucso(preliminary_mitre_candidates=()))

        await mitre_mapping.run(state, llm=fake_llm)

        assert fake_llm.calls == []

    async def test_make_run_closure_wires_both_dependencies_through(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={"selected": [{"technique_id": "T1078", "reasoning": "x"}]}
        )
        fake_memory = FakeMemoryManager()
        node_fn = mitre_mapping.make_run(fake_llm, fake_memory)
        state = initial_state(make_ucso(preliminary_mitre_candidates=("T1078",)))

        result = await node_fn(state)

        assert result["mitre_mapping"].technique_ids == ("T1078",)
        assert len(fake_memory.retrieve_calls) == 1


class TestStubNodes:
    async def test_threat_intel_returns_empty_verdicts(self) -> None:
        result = await threat_intel.run(initial_state(make_ucso()))
        assert result["threat_intel"].verdicts == ()

    async def test_investigation_contributes_no_evidence(self) -> None:
        result = await investigation.run(initial_state(make_ucso()))
        assert result["investigation"].additional_evidence == ()

    async def test_explanation_narrates_the_decision_when_present(self) -> None:
        state = initial_state(make_ucso())
        state["decision"] = DecisionResult(
            recommended_action="escalate", confidence=Confidence(0.6), reasoning="test"
        )

        result = await explanation.run(state)

        assert "escalate" in result["explanation"].narrative

    async def test_explanation_handles_no_decision_yet(self) -> None:
        result = await explanation.run(initial_state(make_ucso()))
        assert "No decision" in result["explanation"].narrative


class TestRiskAssessmentNode:
    async def test_low_severity_low_risk_event_scores_low(self) -> None:
        state = initial_state(
            make_ucso(
                known_malicious=False,
                is_anomalous_location=False,
                asset=None,
                severity=Severity.INFORMATIONAL,
            )
        )

        result = await risk_assessment.run(state)

        assert result["risk_assessment"].final_score.value < 25.0
        assert result["risk_assessment"].final_score.band.value == "low"

    async def test_known_malicious_and_anomalous_geo_and_critical_asset_score_higher(self) -> None:
        baseline_state = initial_state(make_ucso())
        elevated_state = initial_state(
            make_ucso(known_malicious=True, is_anomalous_location=True)
        )

        baseline = await risk_assessment.run(baseline_state)
        elevated = await risk_assessment.run(elevated_state)

        assert (
            elevated["risk_assessment"].final_score.value
            > baseline["risk_assessment"].final_score.value
        )

    async def test_rule_component_equals_final_score_when_no_llm(self) -> None:
        result = await risk_assessment.run(initial_state(make_ucso()))
        assessment: RiskAssessmentResult = result["risk_assessment"]
        assert assessment.rule_component_score == assessment.final_score
        assert assessment.llm_component_score is None

    async def test_score_never_exceeds_100(self) -> None:
        state = initial_state(
            make_ucso(
                known_malicious=True,
                is_anomalous_location=True,
                severity=Severity.CRITICAL,
            )
        )

        result = await risk_assessment.run(state)

        assert result["risk_assessment"].final_score.value <= 100.0

    async def test_correlation_and_mitre_evidence_widen_the_rule_component(self) -> None:
        bare_state = initial_state(make_ucso(preliminary_mitre_candidates=()))
        richer_state = initial_state(make_ucso(preliminary_mitre_candidates=()))
        richer_state["mitre_mapping"] = MitreMappingResult(
            technique_ids=("T1110",), confidence=Confidence(0.75)
        )
        richer_state["correlation"] = CorrelationResult(
            related_event_count=0,
            related_incident_ids=(),
            campaign_matches=(
                CampaignMatch(incident_id="inc-1", risk_score=90.0, created_at=datetime.now(UTC)),
            ),
        )

        bare = await risk_assessment.run(bare_state)
        richer = await risk_assessment.run(richer_state)

        assert (
            richer["risk_assessment"].rule_component_score.value
            > bare["risk_assessment"].rule_component_score.value
        )

    async def test_llm_component_is_weighted_and_combined_not_substituted(self) -> None:
        fake_llm = FakeLlmClient(json_response={"score": 0, "reasoning": "looks benign to me"})
        # Rule component will be > 0 (default make_ucso has medium severity),
        # so if the LLM's opinion (0) were ever substituted for the final
        # score instead of blended, final_score would be exactly 0.
        state = initial_state(make_ucso())

        result = await risk_assessment.run(state, llm=fake_llm)

        assessment = result["risk_assessment"]
        assert assessment.llm_component_score is not None
        assert assessment.llm_component_score.value == 0.0
        assert assessment.final_score.value > 0.0  # never fully overridden by the LLM
        assert assessment.final_score.value < assessment.rule_component_score.value
        expected = 0.6 * assessment.rule_component_score.value + 0.4 * 0.0
        assert assessment.final_score.value == round(expected, 1)

    async def test_llm_reasoning_recorded_as_a_contributing_factor(self) -> None:
        fake_llm = FakeLlmClient(json_response={"score": 50, "reasoning": "moderate concern"})
        state = initial_state(make_ucso())

        result = await risk_assessment.run(state, llm=fake_llm)

        factors = result["risk_assessment"].contributing_factors
        assert any(
            f.factor == "llm_reasoning" and f.description == "moderate concern" for f in factors
        )

    async def test_llm_call_failure_falls_back_to_rule_only(self) -> None:
        fake_llm = FakeLlmClient(raise_error=TimeoutError("simulated"))
        state = initial_state(make_ucso())

        result = await risk_assessment.run(state, llm=fake_llm)

        assessment = result["risk_assessment"]
        assert assessment.llm_component_score is None
        assert assessment.final_score == assessment.rule_component_score

    async def test_out_of_range_llm_score_falls_back_to_rule_only(self) -> None:
        fake_llm = FakeLlmClient(json_response={"score": 500, "reasoning": "bad model output"})
        state = initial_state(make_ucso())

        result = await risk_assessment.run(state, llm=fake_llm)

        assessment = result["risk_assessment"]
        assert assessment.llm_component_score is None
        assert assessment.final_score == assessment.rule_component_score

    async def test_non_numeric_llm_score_falls_back_to_rule_only(self) -> None:
        fake_llm = FakeLlmClient(json_response={"score": "high", "reasoning": "not a number"})
        state = initial_state(make_ucso())

        result = await risk_assessment.run(state, llm=fake_llm)

        assert result["risk_assessment"].llm_component_score is None

    async def test_make_run_closure_wires_the_llm_through(self) -> None:
        fake_llm = FakeLlmClient(json_response={"score": 20, "reasoning": "x"})
        node_fn = risk_assessment.make_run(fake_llm)

        result = await node_fn(initial_state(make_ucso()))

        assert result["risk_assessment"].llm_component_score is not None


class TestDecisionNode:
    async def test_high_risk_escalates(self) -> None:
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(90.0),
            llm_component_score=None,
            final_score=RiskScore(90.0),
        )

        result = await decision.run(state)

        assert result["decision"].recommended_action == "escalate"

    async def test_low_risk_suppresses(self) -> None:
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(5.0),
            llm_component_score=None,
            final_score=RiskScore(5.0),
        )

        result = await decision.run(state)

        assert result["decision"].recommended_action == "suppress"

    async def test_missing_risk_assessment_defaults_to_low_band_suppress(self) -> None:
        result = await decision.run(initial_state(make_ucso()))
        assert result["decision"].recommended_action == "suppress"

    async def test_llm_cannot_downgrade_a_high_risk_event_below_the_floor(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={"action": "suppress", "confidence": 0.9, "reasoning": "trust me"}
        )
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(90.0),
            llm_component_score=None,
            final_score=RiskScore(90.0),
        )

        result = await decision.run(state, llm=fake_llm)

        # "suppress" is outside the allowed set for a high-risk band, so it
        # must be rejected — the floor ("escalate") is used instead.
        assert result["decision"].recommended_action == "escalate"

    async def test_llm_cannot_auto_remediate_a_low_risk_event(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={
                "action": "auto_remediate_candidate",
                "confidence": 0.9,
                "reasoning": "trust me",
            }
        )
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(5.0),
            llm_component_score=None,
            final_score=RiskScore(5.0),
        )

        result = await decision.run(state, llm=fake_llm)

        assert result["decision"].recommended_action == "suppress"

    async def test_auto_remediate_candidate_requires_a_playbook_citation(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={
                "action": "auto_remediate_candidate",
                "confidence": 0.9,
                "reasoning": "matches a known pattern",
            }
        )
        fake_memory = FakeMemoryManager(retrieve_results=())  # nothing retrieved
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(90.0),
            llm_component_score=None,
            final_score=RiskScore(90.0),
        )

        result = await decision.run(state, llm=fake_llm, memory=fake_memory)

        assert result["decision"].recommended_action == "escalate"
        assert "downgraded" in result["decision"].reasoning

    async def test_auto_remediate_candidate_reachable_with_a_real_citation(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={
                "action": "auto_remediate_candidate",
                "confidence": 0.9,
                "reasoning": "matches playbook-brute-force-authentication exactly",
            }
        )
        fake_memory = FakeMemoryManager(
            retrieve_results=(
                RetrievedDocument(
                    text="x",
                    score=0.9,
                    payload={"doc_id": "playbook-brute-force-authentication"},
                    source_ref="playbook-brute-force-authentication",
                ),
            )
        )
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(90.0),
            llm_component_score=None,
            final_score=RiskScore(90.0),
        )

        result = await decision.run(state, llm=fake_llm, memory=fake_memory)

        assert result["decision"].recommended_action == "auto_remediate_candidate"
        assert result["decision"].retrieved_playbook_ids == ("playbook-brute-force-authentication",)

    async def test_llm_call_failure_falls_back_to_the_floor_action(self) -> None:
        fake_llm = FakeLlmClient(raise_error=TimeoutError("simulated"))
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(90.0),
            llm_component_score=None,
            final_score=RiskScore(90.0),
        )

        result = await decision.run(state, llm=fake_llm)

        assert result["decision"].recommended_action == "escalate"
        assert result["decision"].confidence.value == 0.5

    async def test_make_run_closure_wires_both_dependencies_through(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={"action": "escalate", "confidence": 0.8, "reasoning": "x"}
        )
        fake_memory = FakeMemoryManager()
        node_fn = decision.make_run(fake_llm, fake_memory)
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(90.0),
            llm_component_score=None,
            final_score=RiskScore(90.0),
        )

        result = await node_fn(state)

        assert result["decision"].recommended_action == "escalate"
        assert len(fake_memory.retrieve_calls) == 1


class TestReportNode:
    async def test_assembles_summary_from_upstream_nodes(self) -> None:
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(80.0),
            llm_component_score=None,
            final_score=RiskScore(80.0),
        )
        state["decision"] = DecisionResult(
            recommended_action="escalate", confidence=Confidence(0.6), reasoning="x"
        )
        state["mitre_mapping"] = (await mitre_mapping.run(state))["mitre_mapping"]
        state["evidence_log"] = (await parser.run(state))["evidence_log"]

        result = await report.run(state)

        r = result["report"]
        assert r.recommended_action == "escalate"
        assert r.risk_score.value == 80.0
        assert "escalate" in r.summary
        assert r.evidence_count == len(state["evidence_log"])

    async def test_incomplete_run_still_produces_a_report(self) -> None:
        result = await report.run(initial_state(make_ucso()))
        r = result["report"]
        assert r.recommended_action is None
        assert r.risk_score is None
        assert "incomplete run" in r.summary
        assert r.confidence.value == 0.3  # honest low confidence, nothing decided

    async def test_llm_narrative_is_used_when_available(self) -> None:
        fake_llm = FakeLlmClient(
            json_response={"narrative": "A synthesized investigation summary."}
        )
        state = initial_state(make_ucso())
        state["decision"] = DecisionResult(
            recommended_action="escalate", confidence=Confidence(0.6), reasoning="x"
        )

        result = await report.run(state, llm=fake_llm)

        assert result["report"].narrative == "A synthesized investigation summary."

    async def test_narrative_falls_back_to_explanation_stub_when_llm_absent(self) -> None:
        state = initial_state(make_ucso())
        state["explanation"] = ExplanationResult(
            narrative="Explanation stub narrative.", confidence=Confidence(0.5)
        )

        result = await report.run(state, llm=None)

        assert result["report"].narrative == "Explanation stub narrative."

    async def test_narrative_falls_back_to_headline_when_llm_call_fails(self) -> None:
        fake_llm = FakeLlmClient(raise_error=TimeoutError("simulated"))
        state = initial_state(make_ucso())

        result = await report.run(state, llm=fake_llm)

        # No explanation set either, so the final fallback is the headline
        # itself — which, with no explanation, is also exactly `summary`.
        assert result["report"].narrative == result["report"].summary

    async def test_assembles_full_traceable_fields_from_upstream(self) -> None:
        state = initial_state(make_ucso())
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(80.0),
            llm_component_score=RiskScore(70.0),
            final_score=RiskScore(76.0),
            contributing_factors=(ContributingFactor("severity", 30.0, "severity=medium"),),
        )
        state["decision"] = DecisionResult(
            recommended_action="escalate",
            confidence=Confidence(0.8),
            reasoning="matched a known pattern",
            retrieved_playbook_ids=("playbook-1",),
        )
        state["mitre_mapping"] = MitreMappingResult(
            technique_ids=("T1110",),
            confidence=Confidence(0.75),
            retrieved_candidate_ids=("T1110", "T1071"),
        )

        result = await report.run(state)

        r = result["report"]
        assert r.contributing_factors == state["risk_assessment"].contributing_factors
        assert r.decision_reasoning == "matched a known pattern"
        assert r.retrieved_playbook_ids == ("playbook-1",)
        assert r.retrieved_mitre_candidate_ids == ("T1110", "T1071")
        assert r.confidence.value == 0.8  # decision's confidence, not a guess
        assert len(r.evidence_trail) == r.evidence_count

    async def test_make_run_closure_wires_the_llm_through(self) -> None:
        fake_llm = FakeLlmClient(json_response={"narrative": "closure narrative"})
        node_fn = report.make_run(fake_llm)

        result = await node_fn(initial_state(make_ucso()))

        assert result["report"].narrative == "closure narrative"
