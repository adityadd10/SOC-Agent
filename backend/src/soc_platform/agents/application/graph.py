"""LangGraph wiring for Layer 6 (docs/architecture/02-folder-structure.md
places this file, not `infrastructure/`, as the orchestrator's home — the
one documented exception to "application never imports a framework" in
this codebase, because LangGraph's `StateGraph` *is* the application-layer
orchestration logic here, not swappable infrastructure behind a port).

**Graph shape** — docs/architecture/01-system-architecture.md's Layer 6
diagram, resolved into a real dependency order:

    Parser --> Correlation ----------------\
    Parser --> MITRE Mapping ---------------+--> Risk Assessment --> Decision
    Parser --> Threat Intelligence (stub) --+                            |
    Parser --> Investigation (stub) --------/                            v
                                                          Explanation (stub) --> Report

Parser fans out to all four first-layer nodes; all four fan into Risk
Assessment. This fan-in is safe because all four predecessors run in the
*same* LangGraph superstep (they're all direct, parallel children of
Parser) — LangGraph joins simultaneous predecessors into exactly one
downstream execution, the natural "parallel evidence gathering" shape the
architecture doc describes.

**Two real bugs caught only by actually running this against live data,
not by reading the diagram or passing unit tests against fakes** — the
diagram's ASCII layout puts Explanation on its own line below "Decision -->
Report", ambiguous about which node feeds it:

1. The first version read that as "Explanation is a sibling of Decision,
   both fed by Risk Assessment." Every unit test passed (none exercised the
   *narrative text*, only field presence) and import-linter/ruff were
   clean, but the first live run against real M17 event data produced a
   wrong report: "escalate (risk 60/100 high). No decision available yet."
   `explanation.py` reads `state["decision"]` to build its narrative — but
   as a sibling in the same superstep as Decision, it ran without ever
   seeing Decision's output.
2. The obvious-looking fix — add `decision -> explanation` *and keep*
   `decision -> report` (so Report still fans in from both Decision and
   Explanation directly) — introduced a second, worse bug: Decision and
   Explanation now complete in *different* supersteps (Explanation depends
   on Decision, so it necessarily runs one superstep later), so Report's
   two incoming edges fired in two different supersteps instead of
   joining — LangGraph doesn't wait, it schedules Report a second time,
   running the whole node twice per graph execution (caught by
   `test_graph.py`'s "no duplicate node names" assertion: 10 completed
   nodes recorded for a 9-node graph).

The actual fix is a single linear chain for this whole tail:
`risk_assessment -> decision -> explanation -> report`, with no direct
`decision -> report` edge. `AgentState` is one shared object, not a
message passed hop-to-hop, so Report can still read `state["decision"]`
directly even without a graph edge from Decision to Report — the edge only
needs to guarantee *ordering* (Decision has already run by the time Report
does), which the chain does. Nine nodes either way, matching this module's
"all 9 nodes wired" deliverable — both fixes changed edges, never the node
count.

**Dependency injection (Modules M25-M30)**: `build_graph()`/`compile_graph()`
take optional `llm: LlmClient | None` and `memory: MemoryManagerService |
None`, threaded via real closures (not `functools.partial` — a
partial-wrapped coroutine function isn't reliably detected as one by every
coroutine-function check LangGraph's node dispatch might use) to whichever
nodes currently have real logic: Parser, Risk Assessment, and Report take
`llm` only (`parser.make_run(llm)`, `risk_assessment.make_run(llm)`,
`report.make_run(llm)`), Correlation takes `memory` only
(`correlation.make_run(memory)`), and MITRE Mapping and Decision take both
(`mitre_mapping.make_run(llm, memory)`, `decision.make_run(llm, memory)`).
Both parameters default to `None` (what every non-live test uses), making
every DI'd node run in M24's structural-only mode — the graph's topology
and every other node are completely unaffected by whether either
dependency is wired in.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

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
from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.ports import LlmClient
from soc_platform.knowledge.application.memory_manager import MemoryManagerService


def build_graph(
    llm: LlmClient | None = None, memory: MemoryManagerService | None = None
) -> StateGraph:
    graph = StateGraph(AgentState)

    graph.add_node(parser.NODE_NAME, parser.make_run(llm))
    graph.add_node(correlation.NODE_NAME, correlation.make_run(memory))
    graph.add_node(mitre_mapping.NODE_NAME, mitre_mapping.make_run(llm, memory))
    graph.add_node(threat_intel.NODE_NAME, threat_intel.run)
    graph.add_node(investigation.NODE_NAME, investigation.run)
    graph.add_node(risk_assessment.NODE_NAME, risk_assessment.make_run(llm))
    graph.add_node(decision.NODE_NAME, decision.make_run(llm, memory))
    graph.add_node(explanation.NODE_NAME, explanation.run)
    graph.add_node(report.NODE_NAME, report.make_run(llm))

    graph.add_edge(START, parser.NODE_NAME)

    # Parser fans out to every first-layer node.
    graph.add_edge(parser.NODE_NAME, correlation.NODE_NAME)
    graph.add_edge(parser.NODE_NAME, mitre_mapping.NODE_NAME)
    graph.add_edge(parser.NODE_NAME, threat_intel.NODE_NAME)
    graph.add_edge(parser.NODE_NAME, investigation.NODE_NAME)

    # All four fan into Risk Assessment.
    graph.add_edge(correlation.NODE_NAME, risk_assessment.NODE_NAME)
    graph.add_edge(mitre_mapping.NODE_NAME, risk_assessment.NODE_NAME)
    graph.add_edge(threat_intel.NODE_NAME, risk_assessment.NODE_NAME)
    graph.add_edge(investigation.NODE_NAME, risk_assessment.NODE_NAME)

    # A single linear chain, not a fan-in — see the module docstring's two
    # "real bug" notes on why Report must have exactly one incoming edge
    # here (from Explanation), not one each from Decision and Explanation.
    graph.add_edge(risk_assessment.NODE_NAME, decision.NODE_NAME)
    graph.add_edge(decision.NODE_NAME, explanation.NODE_NAME)
    graph.add_edge(explanation.NODE_NAME, report.NODE_NAME)

    graph.add_edge(report.NODE_NAME, END)

    return graph


def compile_graph(
    llm: LlmClient | None = None, memory: MemoryManagerService | None = None
) -> CompiledStateGraph:
    return build_graph(llm, memory).compile()
