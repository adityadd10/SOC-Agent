"""Unit tests for the four Layer 7 checks — pure functions, no fakes/mocks
needed beyond the same `AgentState`-shaped fixtures `tests/agents/` already
established.
"""

from __future__ import annotations

from soc_platform.agents.domain.node_results import DecisionResult, MitreMappingResult, ReportResult
from soc_platform.context_engine.domain.models import AssetCriticality
from soc_platform.shared_kernel.domain.value_objects import Confidence, RiskScore
from soc_platform.validation.application.checkers import (
    check_confidence,
    check_grounding,
    check_permission,
    check_policy,
)
from tests.agents.fixtures import make_ucso


def _decision(
    action: str, confidence: float = 0.6, playbooks: tuple[str, ...] = ()
) -> DecisionResult:
    return DecisionResult(
        recommended_action=action,
        confidence=Confidence(confidence),
        reasoning="test",
        retrieved_playbook_ids=playbooks,
    )


class TestCheckPolicy:
    def test_no_decision_passes_trivially(self) -> None:
        passed, _ = check_policy(make_ucso(), None)
        assert passed is True

    def test_suppressing_a_tier0_asset_violates_policy(self) -> None:
        # fixtures.make_ucso()'s default asset is TIER0.
        passed, detail = check_policy(make_ucso(), _decision("suppress"))
        assert passed is False
        assert "tier0" in detail

    def test_suppressing_a_non_critical_asset_is_fine(self) -> None:
        ucso = make_ucso()
        low_tier_asset = ucso.asset.__class__(
            asset_id=ucso.asset.asset_id,
            name=ucso.asset.name,
            criticality=AssetCriticality.TIER3,
            owner=ucso.asset.owner,
            environment=ucso.asset.environment,
        )
        passed, _ = check_policy(make_ucso(asset=low_tier_asset), _decision("suppress"))
        assert passed is True

    def test_escalating_a_tier0_asset_is_not_a_policy_violation(self) -> None:
        passed, _ = check_policy(make_ucso(), _decision("escalate"))
        assert passed is True


class TestCheckConfidence:
    def test_no_decision_fails(self) -> None:
        passed, _ = check_confidence(None)
        assert passed is False

    def test_escalate_has_no_confidence_floor(self) -> None:
        passed, _ = check_confidence(_decision("escalate", confidence=0.01))
        assert passed is True

    def test_suppress_below_threshold_fails(self) -> None:
        passed, detail = check_confidence(_decision("suppress", confidence=0.1))
        assert passed is False
        assert "0.10" in detail

    def test_auto_remediate_requires_the_highest_confidence(self) -> None:
        passed, _ = check_confidence(_decision("auto_remediate_candidate", confidence=0.5))
        assert passed is False
        passed, _ = check_confidence(_decision("auto_remediate_candidate", confidence=0.8))
        assert passed is True


class TestCheckPermission:
    def test_no_decision_passes_trivially(self) -> None:
        passed, _ = check_permission(make_ucso(), None)
        assert passed is True

    def test_auto_remediate_against_an_unidentified_asset_is_denied(self) -> None:
        passed, detail = check_permission(
            make_ucso(asset=None), _decision("auto_remediate_candidate")
        )
        assert passed is False
        assert "unidentified asset" in detail

    def test_auto_remediate_against_a_known_asset_is_permitted(self) -> None:
        passed, _ = check_permission(make_ucso(), _decision("auto_remediate_candidate"))
        assert passed is True

    def test_escalate_is_always_permitted(self) -> None:
        passed, _ = check_permission(make_ucso(asset=None), _decision("escalate"))
        assert passed is True


class TestCheckGrounding:
    def test_no_upstream_nodes_passes_trivially(self) -> None:
        passed, _ = check_grounding(make_ucso(), None, None, None)
        assert passed is True

    def test_ungrounded_mitre_technique_fails(self) -> None:
        mitre = MitreMappingResult(
            technique_ids=("T9999",),  # not in preliminary or retrieved
            confidence=Confidence(0.75),
            retrieved_candidate_ids=("T1110",),
        )
        ucso = make_ucso(preliminary_mitre_candidates=())
        passed, detail = check_grounding(ucso, mitre, None, None)
        assert passed is False
        assert "T9999" in detail

    def test_grounded_mitre_technique_passes(self) -> None:
        mitre = MitreMappingResult(
            technique_ids=("T1110",),
            confidence=Confidence(0.75),
            retrieved_candidate_ids=("T1110",),
        )
        passed, _ = check_grounding(make_ucso(preliminary_mitre_candidates=()), mitre, None, None)
        assert passed is True

    def test_uncited_auto_remediate_fails(self) -> None:
        decision = _decision("auto_remediate_candidate", playbooks=())
        passed, detail = check_grounding(make_ucso(), None, decision, None)
        assert passed is False
        assert "no retrieved playbook citation" in detail

    def test_cited_auto_remediate_passes(self) -> None:
        decision = _decision("auto_remediate_candidate", playbooks=("playbook-1",))
        passed, _ = check_grounding(make_ucso(), None, decision, None)
        assert passed is True

    def test_report_action_mismatching_decision_fails(self) -> None:
        decision = _decision("escalate")
        report = ReportResult(
            summary="x",
            narrative="x",
            risk_score=RiskScore(50.0),
            contributing_factors=(),
            recommended_action="suppress",  # doesn't match decision
            decision_reasoning="x",
            mitre_techniques=(),
            retrieved_mitre_candidate_ids=(),
            retrieved_playbook_ids=(),
            evidence_trail=(),
            evidence_count=0,
            confidence=Confidence(0.5),
        )
        passed, detail = check_grounding(make_ucso(), None, decision, report)
        assert passed is False
        assert "does not match" in detail
