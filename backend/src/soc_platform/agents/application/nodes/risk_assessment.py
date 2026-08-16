"""Risk Assessment node. M24 built a provisional rule-only score. M28 is
the real Risk Assessment Agent — the node CLAUDE.md's "never trust the LLM
alone" rule was written for: `final_score` is a fixed, documented weighted
combination of `rule_component_score` (deterministic, unchanged in spirit
from M24, now widened with M26/M27's real Correlation/MITRE evidence) and
`llm_component_score` (a live Gemma call reasoning over the *full* evidence
set already assembled by every upstream node), never one substituted for
the other.

**The combination is structural, not a prompt convention**: `_RULE_WEIGHT`/
`_LLM_WEIGHT` are fixed constants applied in code after the LLM call
returns, so there is no way for the LLM's opinion alone to become the
final score even if it tried to — the same "mechanism, not a hopeful
instruction" pattern `mitre_mapping.py`'s hallucination-pool check
established in M27, applied here to weighting instead of grounding.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import ContributingFactor, RiskAssessmentResult
from soc_platform.agents.domain.ports import LlmClient, LlmResponseError
from soc_platform.context_engine.domain.models import AssetCriticality
from soc_platform.shared_kernel.domain.value_objects import Confidence, Evidence, RiskScore

logger = logging.getLogger(__name__)

NODE_NAME = "risk_assessment"

_SEVERITY_BASE = {
    "informational": 0.0,
    "low": 10.0,
    "medium": 30.0,
    "high": 60.0,
    "critical": 90.0,
}

_CRITICAL_ASSET_TIERS = (AssetCriticality.TIER0, AssetCriticality.TIER1)

# Rule component keeps the majority weight — CLAUDE.md's "never trust the
# LLM alone" reads most naturally as "the deterministic, auditable half
# always has at least as much say as the model's judgment," not a 50/50
# split that would let a confident-but-wrong LLM opinion swing the result
# as much as every hard rule combined.
_RULE_WEIGHT = 0.6
_LLM_WEIGHT = 0.4

_SYSTEM_INSTRUCTION = (
    "You are a SOC risk-scoring assistant. You will be given a security "
    "event's narrative and the evidence already gathered about it "
    "(correlation, MITRE technique mapping, asset criticality, threat "
    "intel, geo anomaly). Produce your own risk score from 0 (benign) to "
    "100 (critical) based ONLY on the evidence given — do not invent facts "
    "not present. Respond with strict JSON only, exactly this shape: "
    '{"score": <integer 0-100>, "reasoning": "<one short sentence>"}.'
)


def _rule_component(state: AgentState) -> tuple[RiskScore, list[ContributingFactor]]:
    ucso = state["ucso"]
    event = ucso.event
    correlation = state.get("correlation")
    mitre = state.get("mitre_mapping")

    score = _SEVERITY_BASE.get(event.severity.value, 0.0)
    factors = [
        ContributingFactor("severity", score, f"severity={event.severity.value}"),
    ]

    if ucso.threat_intel.known_malicious:
        score += 20.0
        factors.append(
            ContributingFactor("known_malicious_ti", 20.0, "known-malicious TI indicator")
        )
    if ucso.geo is not None and ucso.geo.is_anomalous_location:
        score += 15.0
        factors.append(ContributingFactor("anomalous_geo", 15.0, "anomalous login location"))
    if ucso.asset is not None and ucso.asset.criticality in _CRITICAL_ASSET_TIERS:
        score += 10.0
        factors.append(
            ContributingFactor(
                "critical_asset", 10.0, f"critical asset tier ({ucso.asset.criticality.value})"
            )
        )
    if mitre is not None and mitre.technique_ids:
        score += 10.0
        factors.append(
            ContributingFactor(
                "mitre_mapped", 10.0, f"mapped to {len(mitre.technique_ids)} MITRE technique(s)"
            )
        )
    if correlation is not None and correlation.campaign_matches:
        score += 15.0
        factors.append(
            ContributingFactor(
                "campaign_correlation",
                15.0,
                f"observable shared with {len(correlation.campaign_matches)} other incident(s)",
            )
        )

    return RiskScore(min(score, 100.0)), factors


async def _llm_component(
    llm: LlmClient, state: AgentState, rule_score: RiskScore, factors: list[ContributingFactor]
) -> tuple[RiskScore | None, ContributingFactor | None, str]:
    ucso = state["ucso"]
    event = ucso.event
    parsed = state.get("parsed")
    correlation = state.get("correlation")
    mitre = state.get("mitre_mapping")

    narrative = (parsed.narrative if parsed and parsed.narrative else None) or event.message
    evidence_lines = [f"- {f.description}" for f in factors]
    if correlation is not None:
        evidence_lines.append(
            f"- {correlation.related_event_count} similar event(s) in the last 24h"
        )
    if mitre is not None:
        evidence_lines.append(f"- MITRE techniques: {list(mitre.technique_ids) or 'none mapped'}")

    prompt = (
        f"Event narrative: {narrative}\n"
        f"Event: {event.category}/{event.class_name}/{event.activity_name}\n"
        "Evidence gathered so far:\n" + "\n".join(evidence_lines)
    )

    try:
        result = await llm.generate_json(prompt, system_instruction=_SYSTEM_INSTRUCTION)
        raw_score = result.get("score")
        if not isinstance(raw_score, int | float) or not (0 <= raw_score <= 100):
            raise LlmResponseError(f"score out of range or non-numeric: {raw_score!r}")
        reasoning = str(result.get("reasoning") or "").strip() or "no reasoning given"
        llm_score = RiskScore(float(raw_score))
        factor = ContributingFactor("llm_reasoning", _LLM_WEIGHT, reasoning)
        return llm_score, factor, "LLM-assisted (Gemma)"
    except LlmResponseError as exc:
        logger.warning("Risk Assessment node: Gemma returned an invalid score (%s).", exc)
        return None, None, f"LLM response invalid ({exc}), rule component only"
    except Exception as exc:
        # Deliberately broad — same reasoning as parser.py/mitre_mapping.py:
        # a transient LLM/network failure must degrade, never crash the run.
        logger.warning(
            "Risk Assessment node: Gemma call failed (%s: %s), falling back to rule-only.",
            type(exc).__name__,
            exc,
        )
        return None, None, f"LLM call failed ({type(exc).__name__}), rule component only"


async def run(state: AgentState, *, llm: LlmClient | None = None) -> dict:
    rule_score, factors = _rule_component(state)

    llm_score: RiskScore | None = None
    note = "no LLM configured, rule component only"

    if llm is not None:
        llm_score, llm_factor, note = await _llm_component(llm, state, rule_score, factors)
        if llm_factor is not None:
            factors.append(llm_factor)

    if llm_score is not None:
        final_value = _RULE_WEIGHT * rule_score.value + _LLM_WEIGHT * llm_score.value
        final_score = RiskScore(round(final_value, 1))
    else:
        final_score = rule_score

    result = RiskAssessmentResult(
        rule_component_score=rule_score,
        llm_component_score=llm_score,
        final_score=final_score,
        contributing_factors=tuple(factors),
    )

    evidence = Evidence(
        description=(
            f"Risk score {final_score.value:.0f}/100 ({final_score.band.value}): "
            f"rule={rule_score.value:.0f}"
            + (f", llm={llm_score.value:.0f}" if llm_score is not None else "")
            + f" ({note}). Factors: " + "; ".join(f.description for f in factors)
        ),
        source=None,
        confidence=Confidence(0.75 if llm_score is not None else 0.6),
    )

    return {
        "risk_assessment": result,
        "evidence_log": (evidence,),
        "completed_nodes": (NODE_NAME,),
    }


NodeFn = Callable[[AgentState], Awaitable[dict]]


def make_run(llm: LlmClient | None) -> NodeFn:
    """Closes over the LLM client for graph wiring
    (`application/graph.py`) — same real-closure reasoning as every other
    DI'd node since `parser.make_run(llm)`.
    """

    async def _run(state: AgentState) -> dict:
        return await run(state, llm=llm)

    return _run
