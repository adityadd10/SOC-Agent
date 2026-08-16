"""MITRE Mapping node. M24 passed Layer 4's own `preliminary_mitre_
candidates` straight through. M27 is the real MITRE Mapping Agent: real
Memory Manager retrieval over the MITRE technique reference docs already in
`knowledge_docs` (M19/M21) grounds a live Gemma call, per docs/architecture/
01-system-architecture.md's Layer 6 section ("using rules + Memory Manager
retrieval over MITRE reference docs, not free-form LLM guessing") and
docs/architecture/03-event-schemas.md §5's reconciliation note (this
agent's output supersedes and can disagree with Layer 4's preliminary
candidates, reasoning over the richer evidence Parser/Correlation already
assembled).

**Grounded, not free-form — mechanically, not just by prompt wording**: the
LLM is only ever allowed to *select from* the candidate pool (Layer 4's
preliminary candidates unioned with whatever real MITRE docs semantic
retrieval surfaced), never to invent a technique ID unprompted. Its raw
JSON response is validated against that pool before use; any technique ID
it returns that isn't in the pool is dropped and logged, never silently
trusted — the actual mechanism behind "not free-form LLM guessing," not a
hope that the model complies with an instruction.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import MitreMappingResult
from soc_platform.agents.domain.ports import LlmClient, LlmResponseError
from soc_platform.events.domain.normalized_event import NormalizedEvent
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.domain.retrieval_models import CollectionName
from soc_platform.shared_kernel.domain.value_objects import Confidence, Evidence

logger = logging.getLogger(__name__)

NODE_NAME = "mitre_mapping"

_SYSTEM_INSTRUCTION = (
    "You are a MITRE ATT&CK mapping assistant for a SOC. You are given an "
    "event narrative and a fixed list of CANDIDATE techniques (id, name, "
    "description) already retrieved from the organization's own MITRE "
    "reference library. Select ONLY the candidate technique IDs that "
    "genuinely apply to this event — you may select zero, some, or all of "
    "them, but you must NEVER return a technique ID that is not in the "
    "candidate list; do not invent one. Respond with strict JSON only, "
    'exactly this shape: {"selected": [{"technique_id": "<id from the '
    'candidate list>", "reasoning": "<one short sentence>"}]}.'
)

_RETRIEVAL_TOP_K = 5


async def run(
    state: AgentState,
    *,
    llm: LlmClient | None = None,
    memory: MemoryManagerService | None = None,
) -> dict:
    ucso = state["ucso"]
    event = ucso.event
    parsed = state.get("parsed")
    narrative = (parsed.narrative if parsed and parsed.narrative else None) or event.message

    preliminary = set(ucso.preliminary_mitre_candidates)
    retrieved: dict[str, dict] = {}  # technique_id -> {title, content}

    if memory is not None:
        query = f"{narrative} {event.category} {event.class_name} {event.activity_name}"
        hits = await memory.retrieve(
            query,
            CollectionName.KNOWLEDGE_DOCS.value,
            filters={"doc_type": "mitre_technique"},
            top_k=_RETRIEVAL_TOP_K,
        )
        for hit in hits:
            technique_id = hit.payload.get("doc_id")
            if technique_id:
                retrieved[technique_id] = {
                    "title": hit.payload.get("title", technique_id),
                    "content": hit.payload.get("chunk_text", ""),
                }

    candidate_pool = preliminary | set(retrieved)

    if not candidate_pool:
        technique_ids: tuple[str, ...] = ()
        confidence = Confidence(0.0)
        note = "no candidates from Layer 4 or retrieval"
    elif llm is None:
        technique_ids = tuple(sorted(candidate_pool))
        confidence = Confidence(0.5)
        note = f"{len(candidate_pool)} candidate(s), no LLM configured — unranked pass-through"
    else:
        technique_ids, confidence, note = await _select_with_llm(
            llm, narrative, event, candidate_pool, retrieved
        )

    result = MitreMappingResult(
        technique_ids=technique_ids,
        confidence=confidence,
        retrieved_candidate_ids=tuple(sorted(retrieved)),
    )

    evidence = Evidence(
        description=(
            f"MITRE mapping: {list(technique_ids)} — {note}. "
            f"({len(preliminary)} preliminary, {len(retrieved)} retrieved via Memory Manager)"
        ),
        source=None,
        confidence=confidence,
    )

    return {
        "mitre_mapping": result,
        "evidence_log": (evidence,),
        "completed_nodes": (NODE_NAME,),
    }


async def _select_with_llm(
    llm: LlmClient,
    narrative: str,
    event: NormalizedEvent,
    candidate_pool: set[str],
    retrieved: dict[str, dict],
) -> tuple[tuple[str, ...], Confidence, str]:
    candidate_lines = []
    for technique_id in sorted(candidate_pool):
        info = retrieved.get(technique_id)
        if info:
            candidate_lines.append(f"- {technique_id}: {info['title']} — {info['content'][:200]}")
        else:
            candidate_lines.append(
                f"- {technique_id}: (Layer 4 preliminary candidate, no retrieved description)"
            )

    prompt = (
        f"Event narrative: {narrative}\n"
        f"Event: {event.category}/{event.class_name}/{event.activity_name}, "
        f"severity={event.severity.value}\n"
        "Candidate techniques:\n" + "\n".join(candidate_lines)
    )

    try:
        result = await llm.generate_json(prompt, system_instruction=_SYSTEM_INSTRUCTION)
        selected = result.get("selected", [])
        chosen: list[str] = []
        dropped: list[str] = []
        for item in selected:
            if not isinstance(item, dict):
                continue
            technique_id = str(item.get("technique_id", ""))
            if not technique_id:
                continue
            if technique_id in candidate_pool:
                chosen.append(technique_id)
            else:
                dropped.append(technique_id)

        if dropped:
            logger.warning(
                "MITRE Mapping node: Gemma returned %d technique id(s) outside the "
                "candidate pool, dropped (not trusted): %s",
                len(dropped),
                dropped,
            )

        technique_ids = tuple(dict.fromkeys(chosen))
        note = f"LLM-selected {len(technique_ids)}/{len(candidate_pool)} candidate(s)"
        if dropped:
            note += f", dropped {len(dropped)} out-of-pool id(s)"
        return technique_ids, Confidence(0.75), note
    except LlmResponseError as exc:
        logger.warning("MITRE Mapping node: Gemma returned unparseable JSON (%s).", exc)
        return (
            tuple(sorted(candidate_pool)),
            Confidence(0.5),
            f"LLM response unparseable ({exc}), fell back to unranked candidate pool",
        )
    except Exception as exc:
        # Deliberately broad — same reasoning as parser.py: a transient
        # LLM/network failure must degrade gracefully, never crash the run.
        logger.warning(
            "MITRE Mapping node: Gemma call failed (%s: %s), falling back.",
            type(exc).__name__,
            exc,
        )
        return (
            tuple(sorted(candidate_pool)),
            Confidence(0.5),
            f"LLM call failed ({type(exc).__name__}), fell back to unranked candidate pool",
        )


NodeFn = Callable[[AgentState], Awaitable[dict]]


def make_run(llm: LlmClient | None, memory: MemoryManagerService | None) -> NodeFn:
    """Closes over both dependencies for graph wiring
    (`application/graph.py`) — same real-closure reasoning as
    `parser.make_run(llm)`/`correlation.make_run(memory)`.
    """

    async def _run(state: AgentState) -> dict:
        return await run(state, llm=llm, memory=memory)

    return _run
