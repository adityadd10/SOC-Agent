"""Report node — v1, fully in scope (moved up from v2 per CLAUDE.md's v1
scope). M24 built the graph-completion placeholder proving every upstream
field reaches the terminal node. M30 is the real Report Agent: a live
Gemma call writes an analyst-facing narrative, grounded strictly in the
evidence already assembled by every upstream node — never inventing a new
fact, never recommending a different action than Decision already chose.
Every other field is a direct, traceable assembly of what upstream nodes
computed, not new reasoning — Report's job is to *assemble* the
investigation record CLAUDE.md's "every AI decision must carry confidence,
evidence, reason, supporting alerts, retrieved documents, risk score,
recommended action" rule describes, not to gather new evidence (no
`MemoryManagerService` dependency — Correlation/MITRE Mapping/Decision
already did that).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import (
    DecisionResult,
    ReportResult,
    RiskAssessmentResult,
)
from soc_platform.agents.domain.ports import LlmClient, LlmResponseError
from soc_platform.shared_kernel.domain.value_objects import Confidence

logger = logging.getLogger(__name__)

NODE_NAME = "report"

_SYSTEM_INSTRUCTION = (
    "You are a SOC report-writing assistant. Write a concise (3-5 "
    "sentence), analyst-facing investigation summary using ONLY the "
    "evidence given below — never invent a fact not present, and never "
    "recommend a different action than the one already decided; your job "
    "is to synthesize what was found, not to make a new judgment. Respond "
    'with strict JSON only, exactly this shape: {"narrative": "<summary>"}.'
)


def _headline(
    state: AgentState,
    risk_assessment: RiskAssessmentResult | None,
    decision: DecisionResult | None,
) -> str:
    event = state["ucso"].event
    headline = f"{event.class_name}/{event.activity_name}"
    if risk_assessment and decision:
        headline += (
            f" — {decision.recommended_action} "
            f"(risk {risk_assessment.final_score.value:.0f}/100 "
            f"{risk_assessment.final_score.band.value})"
        )
    else:
        headline += " — incomplete run"
    return headline


async def _write_narrative(llm: LlmClient, state: AgentState, headline: str) -> str | None:
    ucso = state["ucso"]
    parsed = state.get("parsed")
    correlation = state.get("correlation")
    mitre = state.get("mitre_mapping")
    risk_assessment = state.get("risk_assessment")
    decision = state.get("decision")

    lines = [f"Event: {headline}"]
    if parsed and parsed.narrative:
        lines.append(f"Parsed narrative: {parsed.narrative}")
    if ucso.asset:
        lines.append(f"Asset: {ucso.asset.asset_id} ({ucso.asset.criticality.value})")
    if correlation:
        lines.append(
            f"Correlation: {correlation.related_event_count} similar event(s) in 24h, "
            f"{len(correlation.campaign_matches)} campaign match(es)"
        )
    if mitre and mitre.technique_ids:
        lines.append(f"MITRE techniques: {list(mitre.technique_ids)}")
    if risk_assessment:
        factor_text = "; ".join(f.description for f in risk_assessment.contributing_factors)
        lines.append(f"Risk factors: {factor_text}")
    if decision:
        lines.append(f"Decision: {decision.recommended_action} — {decision.reasoning}")

    prompt = "\n".join(lines)

    try:
        result = await llm.generate_json(prompt, system_instruction=_SYSTEM_INSTRUCTION)
        narrative = str(result.get("narrative") or "").strip()
        return narrative or None
    except LlmResponseError as exc:
        logger.warning("Report node: Gemma returned unparseable JSON (%s).", exc)
        return None
    except Exception as exc:
        # Deliberately broad — Report is the graph's terminal node, so a
        # transient LLM/network failure here must degrade, never crash the
        # whole run this late.
        logger.warning(
            "Report node: Gemma call failed (%s: %s), falling back.", type(exc).__name__, exc
        )
        return None


async def run(state: AgentState, *, llm: LlmClient | None = None) -> dict:
    risk_assessment = state.get("risk_assessment")
    decision = state.get("decision")
    explanation = state.get("explanation")
    mitre_mapping = state.get("mitre_mapping")
    evidence_log = state.get("evidence_log", ())

    headline = _headline(state, risk_assessment, decision)
    summary = f"{headline}. {explanation.narrative}" if explanation else headline

    narrative: str | None = None
    if llm is not None:
        narrative = await _write_narrative(llm, state, headline)
    if narrative is None:
        narrative = explanation.narrative if explanation else headline

    confidence = decision.confidence if decision else Confidence(0.3)

    result = ReportResult(
        summary=summary,
        narrative=narrative,
        risk_score=risk_assessment.final_score if risk_assessment else None,
        contributing_factors=risk_assessment.contributing_factors if risk_assessment else (),
        recommended_action=decision.recommended_action if decision else None,
        decision_reasoning=decision.reasoning if decision else None,
        mitre_techniques=mitre_mapping.technique_ids if mitre_mapping else (),
        retrieved_mitre_candidate_ids=(
            mitre_mapping.retrieved_candidate_ids if mitre_mapping else ()
        ),
        retrieved_playbook_ids=decision.retrieved_playbook_ids if decision else (),
        evidence_trail=evidence_log,
        evidence_count=len(evidence_log),
        confidence=confidence,
    )

    return {
        "report": result,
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
