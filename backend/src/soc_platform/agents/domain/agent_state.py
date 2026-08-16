"""`AgentState` — the shared, append-only state LangGraph threads through
all 9 nodes (docs/architecture/03-event-schemas.md §7 deferred this here;
docs/architecture/01-system-architecture.md's Layer 6 section is the
"shared, append-only `AgentState` instead of agents passing messages
peer-to-peer" decision this implements).

Built only from stdlib `typing`/`operator` plus `shared_kernel` and
`context_engine.domain` types — zero framework imports, per
docs/architecture/02-folder-structure.md §3's domain-layer rule. LangGraph
itself only needs `AgentState` to be a `TypedDict` (or a dict-like mapping);
it never has to be imported here to define one.

`evidence_log` and `completed_nodes` use `operator.add` as their LangGraph
reducer: every node returns its own tuple to *append*, not the whole running
log, and LangGraph concatenates automatically — this is what makes the
"nothing is discarded between nodes" audit trail (Layer 6's decision,
`agent_run_steps` in M4 §3) free instead of every node having to know the
full history. Every other field is last-write-wins (exactly one node ever
writes it), the TypedDict default.
"""

from __future__ import annotations

import operator
from typing import Annotated, NotRequired, TypedDict

from soc_platform.agents.domain.node_results import (
    CorrelationResult,
    DecisionResult,
    ExplanationResult,
    InvestigationResult,
    MitreMappingResult,
    ParsedContext,
    ReportResult,
    RiskAssessmentResult,
    ThreatIntelResult,
)
from soc_platform.context_engine.domain.ucso import UnifiedSecurityContext
from soc_platform.shared_kernel.domain.value_objects import Evidence


class AgentState(TypedDict):
    # Input — set once, by whoever invokes the graph (never by a node).
    ucso: UnifiedSecurityContext

    # One field per node, in the order the graph diagram lists them
    # (docs/architecture/01-system-architecture.md's Layer 6 section).
    # NotRequired + `| None` defaults because a node hasn't run until it has
    # — a partially-through-the-graph state is a real, inspectable value
    # (useful for debugging/audit), not an error.
    parsed: NotRequired[ParsedContext | None]
    correlation: NotRequired[CorrelationResult | None]
    mitre_mapping: NotRequired[MitreMappingResult | None]
    threat_intel: NotRequired[ThreatIntelResult | None]
    investigation: NotRequired[InvestigationResult | None]
    risk_assessment: NotRequired[RiskAssessmentResult | None]
    decision: NotRequired[DecisionResult | None]
    explanation: NotRequired[ExplanationResult | None]
    report: NotRequired[ReportResult | None]

    # Append-only audit trail, per CLAUDE.md's "every AI recommendation must
    # be auditable" — reconstructed by the Report node and, eventually,
    # persisted one row per entry into `agent_run_steps` (M31+).
    evidence_log: Annotated[tuple[Evidence, ...], operator.add]
    completed_nodes: Annotated[tuple[str, ...], operator.add]


def initial_state(ucso: UnifiedSecurityContext) -> AgentState:
    """The one place a fresh `AgentState` gets constructed — every reducer
    field needs an explicit empty starting value (LangGraph doesn't invent
    one), so composition roots build state through this function rather than
    hand-rolling the dict at each call site.
    """
    return AgentState(
        ucso=ucso,
        parsed=None,
        correlation=None,
        mitre_mapping=None,
        threat_intel=None,
        investigation=None,
        risk_assessment=None,
        decision=None,
        explanation=None,
        report=None,
        evidence_log=(),
        completed_nodes=(),
    )
