"""Correlation node. M24 built a placeholder surfacing only Layer 4's
pre-computed `historical_context`. M26 is the real Correlation Agent: real
`MemoryManagerService` graph queries — `blast_radius(asset_id)` ("same
asset") and `campaign_by_observable(type, value)` for every network-typed
observable ("same campaign window") — per docs/architecture/
01-system-architecture.md's Layer 6 section. Never imports `qdrant_client`/
`neo4j` directly, only `MemoryManagerService` — CLAUDE.md's gateway rule,
mechanically enforced for `agents.*` since M24 (`pyproject.toml`).

**Honestly still empty against real data today, and that's the correct
current answer, not a bug**: both queries traverse through `Incident` nodes
(docs/architecture/05-neo4j-schema.md §5), and no `Incident` node exists in
the real graph yet — no module in this build has a writer for one (see
`agents/README.md`'s M24 note correcting the "M24's agents create the
first incident" expectation earlier modules' docstrings used as shorthand:
Postgres/Neo4j incident persistence still isn't built). This node's real,
live-tested behavior today is "the wiring is genuinely correct, the current
answer is genuinely empty" — the same honest state M23's own live
`blast_radius` test against a real M18 asset already proved; this module
just proves it again from inside a real graph run instead of a
purpose-built test fixture.

`structural_similarity(incident_id)` is deliberately **not called here**:
it compares one already-persisted incident against others, and this node
runs *before* this event's own incident (if any) would ever be persisted —
there's no `incident_id` to pass yet. Once incident persistence exists,
whichever node creates that row is positioned to call it, not Correlation.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import CorrelationResult
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.domain.retrieval_models import BlastRadiusNode, CampaignMatch
from soc_platform.shared_kernel.domain.value_objects import Confidence, Evidence

NODE_NAME = "correlation"

# Only the observable types a campaign is meaningfully detected against
# today — `SEEN_ON`/`INVOLVES_OBSERVABLE` (M5 §3-4) model network
# indicators; querying a "username" or "hash" observable here would just be
# an always-empty round trip, not wrong, just wasted.
_CAMPAIGN_OBSERVABLE_TYPES = frozenset({"ip", "domain"})


async def run(state: AgentState, *, memory: MemoryManagerService | None = None) -> dict:
    ucso = state["ucso"]
    historical = ucso.historical_context

    blast_radius: tuple[BlastRadiusNode, ...] = ()
    campaign_matches: tuple[CampaignMatch, ...] = ()
    query_note = "no Memory Manager configured"

    if memory is not None:
        if ucso.asset is not None:
            blast_radius = await memory.blast_radius(ucso.asset.asset_id)

        campaign_hits = []
        for obs in ucso.event.observables:
            if obs.type not in _CAMPAIGN_OBSERVABLE_TYPES:
                continue
            campaign_hits.extend(await memory.campaign_by_observable(obs.type, obs.value))
        campaign_matches = tuple(campaign_hits)

        query_note = (
            f"{len(blast_radius)} blast-radius node(s), "
            f"{len(campaign_matches)} campaign match(es) via Memory Manager"
        )

    result = CorrelationResult(
        related_event_count=historical.similar_event_count_24h,
        related_incident_ids=historical.related_incident_ids,
        blast_radius=blast_radius,
        campaign_matches=campaign_matches,
    )

    evidence = Evidence(
        description=(
            f"{historical.similar_event_count_24h} similar event(s) in the last 24h "
            f"(Layer 4 historical context); {query_note}."
        ),
        source=None,
        confidence=Confidence(0.6) if memory is not None else Confidence(0.4),
    )

    return {
        "correlation": result,
        "evidence_log": (evidence,),
        "completed_nodes": (NODE_NAME,),
    }


NodeFn = Callable[[AgentState], Awaitable[dict]]


def make_run(memory: MemoryManagerService | None) -> NodeFn:
    """Closes over a concrete `MemoryManagerService` for graph wiring
    (`application/graph.py`) — mirrors `parser.make_run(llm)`'s reasoning
    exactly: a real `async def` closure, not `functools.partial`.
    """

    async def _run(state: AgentState) -> dict:
        return await run(state, memory=memory)

    return _run
