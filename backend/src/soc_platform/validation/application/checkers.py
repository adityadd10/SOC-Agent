"""The four Layer 7 checks (docs/architecture/01-system-architecture.md's
Layer 7 section) — **all four are rule/structural checks, not another LLM
call asked to "double check"**, per the architecture doc's own explicit
instruction: "consistent with 'never trust the LLM alone' applying to
validation too, not just the original decision." Each is a pure function:
`AgentState`-shaped inputs in, `(passed: bool, detail: str)` out — no I/O,
no ports, nothing to fake in a test beyond the state itself.

Three of the four (`check_grounding` especially) are deliberately a
**second, independent check on guarantees Modules M27/M29 already enforce
structurally** — MITRE Mapping's hallucination-pool check and Decision's
citation requirement. That's not redundant: those checks run *inside* a
single node's own logic and can only ever verify what that one node did;
this module verifies the *whole run's* output after the fact, the same
defense-in-depth instinct as re-checking a lock is closed instead of just
trusting it clicked.
"""

from __future__ import annotations

from soc_platform.agents.domain.node_results import DecisionResult, MitreMappingResult, ReportResult
from soc_platform.context_engine.domain.ucso import UnifiedSecurityContext
from soc_platform.validation.domain.policy import (
    DEFAULT_MIN_CONFIDENCE,
    MIN_CONFIDENCE_BY_ACTION,
    SUPPRESS_FORBIDDEN_ASSET_TIERS,
)


def check_policy(ucso: UnifiedSecurityContext, decision: DecisionResult | None) -> tuple[bool, str]:
    """"Never auto-suppress anything touching a Tier-0 asset" — Layer 7's
    own worked example, implemented exactly."""
    if decision is None:
        return True, "no decision produced yet — nothing to check"
    if (
        decision.recommended_action == "suppress"
        and ucso.asset is not None
        and ucso.asset.criticality in SUPPRESS_FORBIDDEN_ASSET_TIERS
    ):
        return False, (
            f"policy violation: 'suppress' recommended for an event touching a "
            f"{ucso.asset.criticality.value} asset ({ucso.asset.asset_id})"
        )
    return True, "no policy violation found"


def check_confidence(decision: DecisionResult | None) -> tuple[bool, str]:
    """Is confidence above the threshold required for this action class?
    Below it, the output is meant to be routed to human review regardless
    of what Decision recommended — `incidents/application/
    persist_agent_run.py` reads this check's result to make exactly that
    call.
    """
    if decision is None:
        return False, "no decision was produced"
    threshold = MIN_CONFIDENCE_BY_ACTION.get(decision.recommended_action, DEFAULT_MIN_CONFIDENCE)
    if decision.confidence.value < threshold:
        return False, (
            f"confidence {decision.confidence.value:.2f} is below the required "
            f"{threshold:.2f} for '{decision.recommended_action}'"
        )
    return True, (
        f"confidence {decision.confidence.value:.2f} meets the {threshold:.2f} "
        f"threshold for '{decision.recommended_action}'"
    )


def check_permission(
    ucso: UnifiedSecurityContext, decision: DecisionResult | None
) -> tuple[bool, str]:
    """Is this action within what the platform may recommend autonomously?
    v1 has no per-analyst/per-role permission model yet (M4 §3's
    `human_approvals.analyst_id` is deliberately free-text) — the concrete,
    testable v1 rule this check enforces is asset identification: an action
    this consequential can't be recommended against an asset the platform
    couldn't even identify.
    """
    if decision is None:
        return True, "no decision to check"
    if decision.recommended_action == "auto_remediate_candidate" and ucso.asset is None:
        return False, "auto_remediate_candidate is not permitted against an unidentified asset"
    return True, "action is within the platform's permitted autonomy for this asset"


def check_grounding(
    ucso: UnifiedSecurityContext,
    mitre_mapping: MitreMappingResult | None,
    decision: DecisionResult | None,
    report: ReportResult | None,
) -> tuple[bool, str]:
    """Does every claim trace back to actual retrieved/preliminary evidence
    in `AgentState`, or does it assert something unsupported? Deliberately
    checks *structural* facts only (technique ids, playbook citations,
    report/decision agreement) — verifying the LLM-written narrative prose
    itself against structured facts would require another LLM call, which
    the architecture doc's "not another LLM call" instruction rules out.
    """
    problems: list[str] = []

    if mitre_mapping is not None:
        candidate_pool = set(ucso.preliminary_mitre_candidates) | set(
            mitre_mapping.retrieved_candidate_ids
        )
        ungrounded = set(mitre_mapping.technique_ids) - candidate_pool
        if ungrounded:
            problems.append(
                f"MITRE technique(s) not traceable to any candidate pool: {sorted(ungrounded)}"
            )

    if (
        decision is not None
        and decision.recommended_action == "auto_remediate_candidate"
        and not decision.retrieved_playbook_ids
    ):
        problems.append("auto_remediate_candidate recommended with no retrieved playbook citation")

    if (
        report is not None
        and decision is not None
        and report.recommended_action != decision.recommended_action
    ):
        problems.append("report.recommended_action does not match Decision's own output")

    if problems:
        return False, "; ".join(problems)
    return True, (
        "every technique id and cited action traces back to real retrieved/preliminary evidence"
    )
