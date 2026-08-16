"""Decision node. M24 built a deterministic band→action threshold table.
M29 is the real, policy-aware Decision Agent: real Memory Manager
retrieval over the real playbooks in `knowledge_docs` (M21) grounds a live
Gemma call that picks the final action — per docs/architecture/
01-system-architecture.md's Layer 6 section ("turns a risk assessment into
a recommended action... with confidence and required evidence attached").

**Two hard, code-enforced safety constraints — mechanisms, not prompt
wording**, mirroring M27's/M28's "grounded, not free-form" and "weighted,
not substituted" discipline applied to this node's own concern:

1. **The risk band sets a floor the LLM cannot lower.** `high`/`critical`
   risk restricts the LLM's choice to `{escalate, auto_remediate_candidate}`
   — it is structurally unable to downgrade a high-risk event to
   `suppress`. `low`/`medium` risk restricts it to `{suppress, escalate}` —
   a weak-signal event can never be auto-remediated. Both are enforced by
   validating the LLM's returned action against the allowed set for this
   run's band, not by asking nicely.
2. **`auto_remediate_candidate` additionally requires a real citation.**
   Even when the risk band allows it, the LLM's choice is downgraded to
   `escalate` unless at least one real playbook was actually retrieved for
   this event — recommending automated remediation with nothing concrete
   backing it is exactly the "free-form guessing" this project's agents
   consistently refuse to do.

Falls back to the floor action itself (no LLM refinement) if no
`LlmClient`/`MemoryManagerService` is configured or the call fails —
Decision never blocks the graph on an LLM/retrieval hiccup.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import DecisionResult
from soc_platform.agents.domain.ports import LlmClient, LlmResponseError
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.domain.retrieval_models import CollectionName
from soc_platform.shared_kernel.domain.value_objects import Confidence, Evidence, RiskBand

logger = logging.getLogger(__name__)

NODE_NAME = "decision"

# The floor: which actions are even reachable for a given risk band. Every
# band's set includes its own floor action first (the fallback default).
_ALLOWED_ACTIONS_BY_BAND = {
    RiskBand.CRITICAL: ("escalate", "auto_remediate_candidate"),
    RiskBand.HIGH: ("escalate", "auto_remediate_candidate"),
    RiskBand.MEDIUM: ("suppress", "escalate"),
    RiskBand.LOW: ("suppress", "escalate"),
}

_RETRIEVAL_TOP_K = 3

_SYSTEM_INSTRUCTION = (
    "You are a SOC decision-making assistant. Given a risk assessment "
    "summary and any retrieved playbook guidance, choose exactly one "
    "recommended action from the ALLOWED actions list given — never choose "
    "anything outside it. Only choose auto_remediate_candidate if the "
    "retrieved playbook guidance describes a specific, concrete "
    "containment action that clearly applies here; otherwise prefer "
    "escalate. Respond with strict JSON only, exactly this shape: "
    '{"action": "<one of the allowed actions>", "confidence": <0.0-1.0>, '
    '"reasoning": "<one short sentence>"}.'
)


def _floor_action(band: RiskBand) -> str:
    return _ALLOWED_ACTIONS_BY_BAND[band][0]


async def run(
    state: AgentState,
    *,
    llm: LlmClient | None = None,
    memory: MemoryManagerService | None = None,
) -> dict:
    risk_assessment = state.get("risk_assessment")
    band = risk_assessment.final_score.band if risk_assessment else RiskBand.LOW
    allowed_actions = _ALLOWED_ACTIONS_BY_BAND[band]
    floor = _floor_action(band)

    retrieved_playbook_ids: tuple[str, ...] = ()
    if memory is not None:
        ucso = state["ucso"]
        parsed = state.get("parsed")
        mitre = state.get("mitre_mapping")
        narrative = (
            parsed.narrative if parsed and parsed.narrative else None
        ) or ucso.event.message
        query = f"{narrative} {' '.join(mitre.technique_ids) if mitre else ''}".strip()
        hits = await memory.retrieve(
            query,
            CollectionName.KNOWLEDGE_DOCS.value,
            filters={"doc_type": "playbook"},
            top_k=_RETRIEVAL_TOP_K,
        )
        retrieved_playbook_ids = tuple(
            dict.fromkeys(h.payload.get("doc_id") for h in hits if h.payload.get("doc_id"))
        )

    action = floor
    confidence = Confidence(0.5)
    reasoning = f"Risk band '{band.value}' floor action, no LLM refinement."

    if llm is not None:
        action, confidence, reasoning = await _decide_with_llm(
            llm, state, band, allowed_actions, floor, retrieved_playbook_ids
        )

    result = DecisionResult(
        recommended_action=action,
        confidence=confidence,
        reasoning=reasoning,
        retrieved_playbook_ids=retrieved_playbook_ids,
    )

    evidence = Evidence(
        description=(
            f"Decision: {action} (risk band {band.value}, floor {floor}, "
            f"{len(retrieved_playbook_ids)} playbook(s) retrieved). {reasoning}"
        ),
        source=None,
        confidence=confidence,
    )

    return {
        "decision": result,
        "evidence_log": (evidence,),
        "completed_nodes": (NODE_NAME,),
    }


async def _decide_with_llm(
    llm: LlmClient,
    state: AgentState,
    band: RiskBand,
    allowed_actions: tuple[str, ...],
    floor: str,
    retrieved_playbook_ids: tuple[str, ...],
) -> tuple[str, Confidence, str]:
    risk_assessment = state.get("risk_assessment")
    parsed = state.get("parsed")
    ucso = state["ucso"]
    narrative = (parsed.narrative if parsed and parsed.narrative else None) or ucso.event.message

    risk_summary = (
        f"{risk_assessment.final_score.value:.0f}/100 ({band.value})"
        if risk_assessment is not None
        else f"unknown ({band.value})"
    )
    prompt = (
        f"Event narrative: {narrative}\n"
        f"Risk: {risk_summary}\n"
        f"ALLOWED actions for this risk band: {list(allowed_actions)}\n"
        f"Retrieved playbook(s): {list(retrieved_playbook_ids) or 'none retrieved'}"
    )

    try:
        result = await llm.generate_json(prompt, system_instruction=_SYSTEM_INSTRUCTION)
        action = str(result.get("action", ""))
        if action not in allowed_actions:
            logger.warning(
                "Decision node: Gemma chose '%s', outside the allowed set %s for band "
                "'%s' — using the floor action instead.",
                action,
                allowed_actions,
                band.value,
            )
            return floor, Confidence(0.5), f"LLM chose an out-of-band action, floor '{floor}' used"

        if action == "auto_remediate_candidate" and not retrieved_playbook_ids:
            logger.info(
                "Decision node: LLM chose auto_remediate_candidate with no retrieved "
                "playbook citation — downgrading to escalate."
            )
            return (
                "escalate",
                Confidence(0.6),
                "LLM chose auto_remediate_candidate without a playbook citation, "
                "downgraded to escalate",
            )

        raw_confidence = result.get("confidence")
        confidence_value = (
            float(raw_confidence) if isinstance(raw_confidence, int | float) else 0.6
        )
        confidence_value = max(0.0, min(1.0, confidence_value))
        reasoning = str(result.get("reasoning") or "").strip() or "no reasoning given"
        return action, Confidence(confidence_value), f"LLM-assisted (Gemma): {reasoning}"
    except LlmResponseError as exc:
        logger.warning("Decision node: Gemma returned unparseable JSON (%s).", exc)
        return floor, Confidence(0.5), f"LLM response unparseable ({exc}), floor '{floor}' used"
    except Exception as exc:
        # Deliberately broad — same reasoning as every other DI'd node: a
        # transient LLM/network failure must degrade, never crash the run.
        logger.warning(
            "Decision node: Gemma call failed (%s: %s), falling back to floor action.",
            type(exc).__name__,
            exc,
        )
        note = f"LLM call failed ({type(exc).__name__}), floor '{floor}' used"
        return floor, Confidence(0.5), note


NodeFn = Callable[[AgentState], Awaitable[dict]]


def make_run(llm: LlmClient | None, memory: MemoryManagerService | None) -> NodeFn:
    """Closes over both dependencies for graph wiring
    (`application/graph.py`) — same real-closure reasoning as every other
    DI'd node since `parser.make_run(llm)`.
    """

    async def _run(state: AgentState) -> dict:
        return await run(state, llm=llm, memory=memory)

    return _run
