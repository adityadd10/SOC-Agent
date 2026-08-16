"""Parser node — entry point of the graph (docs/architecture/
01-system-architecture.md's Layer 6 section). M24 built the structural-only
skeleton (asset/actor/observables straight off the UCSO). M25 is the real
Parser Agent: a live Gemma call (JSON-mode, via `LlmClient.generate_json()`)
reads `event.message`/`unmapped` — the free text structural extraction
can't reach — and returns a one-sentence narrative plus any entities
mentioned there that aren't already captured.

**The LLM is additive, never authoritative.** Structural entities (asset,
actor, UCSO observables) are always included regardless of what the LLM
returns or whether it's called at all; the LLM can only ever *add* entities
found in free text, never remove or override a structurally-derived one.
If `llm` is `None` (no client configured) or the call fails for any reason
(network, rate limit, malformed JSON), this node falls back to exactly
M24's structural-only behavior and never raises — Parser is the graph's
entry node, so a transient LLM hiccup here must not take the whole run
down with it.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import ParsedContext
from soc_platform.agents.domain.ports import LlmClient, LlmResponseError
from soc_platform.context_engine.domain.ucso import UnifiedSecurityContext
from soc_platform.shared_kernel.domain.value_objects import Confidence, EntityRef, Evidence

logger = logging.getLogger(__name__)

NODE_NAME = "parser"

_SYSTEM_INSTRUCTION = (
    "You are a SOC log-parsing assistant. Given a security event's free-text "
    "message and unmapped raw fields, plus a list of entities already "
    "extracted structurally, do two things: (1) write one concise, factual "
    "sentence narrating what happened — no speculation, no severity "
    "judgment, just what the log says; (2) list any additional entities "
    "mentioned in the free text that are NOT already in the known-entities "
    "list. Never invent an entity that isn't literally present in the text. "
    'Respond with strict JSON only, exactly this shape: {"narrative": '
    '"<one sentence>", "entities": [{"type": "user"|"host"|"ip"|"domain"|'
    '"other", "value": "<string>"}]}. If nothing new is mentioned, return '
    'an empty "entities" list.'
)


def _structural_entities(ucso: UnifiedSecurityContext) -> list[EntityRef]:
    event = ucso.event
    entities: list[EntityRef] = []
    if ucso.asset is not None:
        entities.append(EntityRef("asset", ucso.asset.asset_id))
    if ucso.actor is not None:
        entities.append(EntityRef("user", ucso.actor.user_id))
    entities.extend(EntityRef("observable", obs.value) for obs in event.observables)
    return entities


async def run(state: AgentState, *, llm: LlmClient | None = None) -> dict:
    ucso = state["ucso"]
    event = ucso.event
    structural_entities = _structural_entities(ucso)

    narrative: str | None = None
    llm_entities: list[EntityRef] = []
    confidence = Confidence(1.0)
    parse_note = "structural-only (no LLM client configured)"

    if llm is not None:
        try:
            known = [f"{e.entity_type}:{e.entity_id}" for e in structural_entities]
            result = await llm.generate_json(
                f"event message: {event.message!r}\n"
                f"unmapped fields: {event.unmapped!r}\n"
                f"known entities already extracted: {known}",
                system_instruction=_SYSTEM_INSTRUCTION,
            )
            narrative = str(result.get("narrative") or "").strip() or None
            llm_entities = [
                EntityRef(str(e.get("type", "other")), str(e["value"]))
                for e in result.get("entities", [])
                if isinstance(e, dict) and e.get("value")
            ]
            confidence = Confidence(0.7)
            parse_note = "LLM-assisted (Gemma)"
        except LlmResponseError as exc:
            # The expected failure mode: the model didn't honor JSON mode.
            logger.warning("Parser node: Gemma returned unparseable JSON (%s).", exc)
            confidence = Confidence(0.5)
            parse_note = f"structural-only (LLM response unparseable: {exc})"
        except Exception as exc:
            # Deliberately broad — see module docstring: a transient LLM/network
            # failure at the graph's entry node must degrade, never crash the
            # whole run. Anything the SDK itself raises (auth, rate limit,
            # timeout, ...) gets the same graceful fallback.
            logger.warning(
                "Parser node: Gemma call failed (%s: %s), falling back to "
                "structural-only parse.",
                type(exc).__name__,
                exc,
            )
            confidence = Confidence(0.5)
            parse_note = f"structural-only (LLM call failed: {type(exc).__name__})"

    # De-dup while preserving order — EntityRef is a frozen dataclass
    # (hashable), and dict keys preserve first-insertion order.
    all_entities = tuple(dict.fromkeys((*structural_entities, *llm_entities)))

    parsed = ParsedContext(
        entities=all_entities,
        candidate_alert_type=event.activity_name,
        narrative=narrative,
    )

    evidence = Evidence(
        description=(
            f"Parsed {event.class_name}/{event.activity_name} "
            f"({len(all_entities)} entities, {parse_note})."
            + (f" Narrative: {narrative}" if narrative else "")
        ),
        source=EntityRef("event", str(event.normalized_event_id)),
        confidence=confidence,
    )

    return {
        "parsed": parsed,
        "evidence_log": (evidence,),
        "completed_nodes": (NODE_NAME,),
    }


NodeFn = Callable[[AgentState], Awaitable[dict]]


def make_run(llm: LlmClient | None) -> NodeFn:
    """Closes over a concrete `LlmClient` for graph wiring
    (`application/graph.py`), keeping `run()` itself directly unit-testable
    with `run(state, llm=fake)` — a genuine `async def` closure rather than
    `functools.partial`, since `functools.partial`-wrapping a coroutine
    function is not reliably detected as one by every coroutine-function
    check LangGraph's node dispatch might use.
    """

    async def _run(state: AgentState) -> dict:
        return await run(state, llm=llm)

    return _run
