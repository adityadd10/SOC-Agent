"""Per-node output contracts for the Layer 6 orchestrator
(docs/architecture/01-system-architecture.md's Layer 6 section,
docs/architecture/02-folder-structure.md's "node I/O contracts" note).

Module M24 fixes every node's *shape* — this is the "state schema" half of
this module's "all 9 nodes wired, state schema" deliverable — but only the
three v2 nodes (`ThreatIntelResult`/`InvestigationResult`/`ExplanationResult`)
get their *final* shape here, per the architecture doc's explicit call: "a
stub node in v1 still has its input/output contract fixed... this means v2
adds an implementation behind an existing seam instead of restructuring the
graph." The six v1 node result types below are expected to be widened (not
replaced) by the module that implements each node for real — the same
"design now, populate later" discipline M18's ports and M20's HistoricalContext
already established, applied here to types instead of data.

Framework-free per docs/architecture/02-folder-structure.md §3 — plain
dataclasses built only from `shared_kernel` value objects.
"""

from __future__ import annotations

from dataclasses import dataclass

from soc_platform.knowledge.domain.retrieval_models import BlastRadiusNode, CampaignMatch
from soc_platform.shared_kernel.domain.value_objects import (
    Confidence,
    EntityRef,
    Evidence,
    RiskScore,
)


@dataclass(frozen=True, slots=True)
class ParsedContext:
    """Parser node output. M24: entities pulled straight off the UCSO
    (asset/actor/observables), `candidate_alert_type` is the event's own
    `activity_name`.

    M25 adds `narrative`: a one-sentence, Gemma-generated plain-English
    description of the event, and widens `entities` with anything the model
    finds mentioned in `event.message`/`unmapped` that structural extraction
    missed — genuinely useful now that a live LLM call is wired (M24
    deferred exactly this). `narrative` is `None` whenever no LLM client was
    given to the node or the call failed — Parser degrades to M24's
    structural-only behavior rather than ever blocking the graph on an LLM
    hiccup; see `agents/application/nodes/parser.py`.
    """

    entities: tuple[EntityRef, ...]
    candidate_alert_type: str | None
    narrative: str | None = None


@dataclass(frozen=True, slots=True)
class CorrelationResult:
    """Correlation node output. `related_event_count`/`related_incident_ids`
    come from Layer 4's pre-computed `historical_context` (M20, real
    Postgres data). M26 adds `blast_radius`/`campaign_matches`: real
    `MemoryManagerService` graph queries (`blast_radius(asset_id)`,
    `campaign_by_observable(type, value)`) — both reuse `knowledge.domain.
    retrieval_models`' own result types rather than redefining them, and
    both are honestly empty against real data today, since no `Incident`
    node exists yet for either query to traverse through (see
    `agents/application/nodes/correlation.py`).
    """

    related_event_count: int
    related_incident_ids: tuple[str, ...]
    blast_radius: tuple[BlastRadiusNode, ...] = ()
    campaign_matches: tuple[CampaignMatch, ...] = ()


@dataclass(frozen=True, slots=True)
class MitreMappingResult:
    """MITRE Mapping node output. M24: passed the UCSO's own
    `preliminary_mitre_candidates` through unchanged, fixed low confidence.

    M27 replaces the body with the real agent: `technique_ids` is now
    grounded selection — the union of Layer 4's preliminary candidates and
    whatever real MITRE technique docs semantic retrieval surfaced, with a
    live Gemma call (when configured) *selecting from* that pool, never
    inventing outside it (docs/architecture/01-system-architecture.md's "not
    free-form LLM guessing"). `retrieved_candidate_ids` records what
    retrieval actually surfaced, kept separate from the final
    `technique_ids` so the evidence trail shows what was considered vs. what
    was chosen — the concrete audit trail CLAUDE.md's "every AI
    recommendation must be auditable" asks for.
    """

    technique_ids: tuple[str, ...]
    confidence: Confidence
    retrieved_candidate_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ThreatIntelResult:
    """Threat Intelligence node — **v2 stub**, final shape (not a
    placeholder to be widened): input is the entities the Parser extracted,
    output is a TI verdict per entity plus one overall confidence, per
    docs/architecture/01-system-architecture.md's Layer 6 section. v1's
    `run()` always returns an empty verdict set at fixed confidence 0.5 —
    Context Engine (Layer 4) already supplies the baseline TI lookup this
    node would deepen.
    """

    verdicts: tuple[str, ...]
    confidence: Confidence


@dataclass(frozen=True, slots=True)
class InvestigationResult:
    """Investigation node — **v2 stub**, final shape: would perform deeper
    multi-hop evidence gathering for ambiguous cases before risk scoring;
    v1's `run()` is a pass-through contributing no additional evidence at
    fixed confidence 0.5.
    """

    additional_evidence: tuple[Evidence, ...]
    confidence: Confidence


@dataclass(frozen=True, slots=True)
class ContributingFactor:
    """One line of the "explainable" in explainable risk scoring — matches
    `docs/architecture/04-postgres-schema.md` §3's `risk_assessments.
    contributing_factors` JSONB shape exactly: `{factor, weight,
    description}`. Both the rule component's deterministic factors and the
    LLM component's own reasoning are recorded as one of these each, so an
    analyst reading `contributing_factors` sees the same breakdown whether
    a point came from a hard rule or a model's judgment — never a
    black-box number.
    """

    factor: str
    weight: float
    description: str


@dataclass(frozen=True, slots=True)
class RiskAssessmentResult:
    """Risk Assessment node output. M24: `final_score` equalled
    `rule_component_score` — no LLM component existed yet.

    M28 adds the real combination CLAUDE.md's "never trust the LLM alone"
    rule was written for: `llm_component_score` (a live Gemma call reasoning
    over the full evidence set — correlation, MITRE mapping, asset
    criticality, TI/geo signal — producing its own 0-100 opinion) is
    combined with `rule_component_score` via a fixed, documented weighting
    (`agents/application/nodes/risk_assessment.py`'s `_RULE_WEIGHT`/
    `_LLM_WEIGHT`), never substituted for it. `llm_component_score` is
    `None` — and `final_score` honestly equals `rule_component_score` — only
    when no `LlmClient` was configured or the call failed; the rule
    component alone is never allowed to silently masquerade as a
    successful combination.
    """

    rule_component_score: RiskScore
    llm_component_score: RiskScore | None
    final_score: RiskScore
    contributing_factors: tuple[ContributingFactor, ...] = ()


@dataclass(frozen=True, slots=True)
class DecisionResult:
    """Decision node output. M24: a deterministic threshold read straight
    off `RiskAssessmentResult.final_score.band` (M4 §3's `decisions.
    recommended_action` values).

    M29 makes this the real policy-aware Decision Agent: the risk band
    still sets a hard, code-enforced *floor* on how severe the LLM's chosen
    action may be (it can raise, never lower, `agents/application/nodes/
    decision.py`'s `_allowed_actions()`), and `auto_remediate_candidate`
    additionally requires at least one real retrieved playbook citation
    (`retrieved_playbook_ids` non-empty) — a grounded recommendation, not a
    guess, mirroring M27's hallucination-pool check applied to *actions*
    instead of MITRE technique IDs.
    """

    recommended_action: str  # "escalate" | "suppress" | "auto_remediate_candidate"
    confidence: Confidence
    reasoning: str
    retrieved_playbook_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExplanationResult:
    """Explanation node — **v2 stub**, final shape: would generate a
    dedicated analyst-facing narrative, kept separate from the Report
    Agent's structured output per the architecture doc. v1's `run()` returns
    a fixed, templated one-line narrative at fixed confidence 0.5.
    """

    narrative: str
    confidence: Confidence


@dataclass(frozen=True, slots=True)
class ReportResult:
    """Report node output. M24 assembled only what the skeleton's upstream
    nodes actually produced — a one-line `summary`, a bare `evidence_count`.

    M30 is the real, "fully implemented v1" Report Agent
    (docs/architecture/01-system-architecture.md's Layer 6 section): a live
    Gemma call writes `narrative` — an analyst-facing prose synthesis
    grounded strictly in the evidence already gathered (never new
    speculation, never a new judgment) — and every other field is a direct,
    traceable assembly of what upstream nodes already computed, matching
    CLAUDE.md's "every AI decision must carry confidence, evidence, reason,
    supporting alerts, retrieved documents, risk score, recommended action"
    rule field-for-field: `contributing_factors` (risk breakdown),
    `evidence_trail` (the full append-only log, not just a count),
    `decision_reasoning` (reason), `retrieved_mitre_candidate_ids`/
    `retrieved_playbook_ids` (retrieved documents), `risk_score`
    (risk score), `recommended_action` (recommended action), `confidence`
    (confidence). Falls back to Explanation's stub narrative, then a plain
    templated headline, if no `LlmClient` is configured or the call fails —
    Report is the graph's terminal node; nothing after it can recover from
    a crash here.
    """

    summary: str
    narrative: str | None
    risk_score: RiskScore | None
    contributing_factors: tuple[ContributingFactor, ...]
    recommended_action: str | None
    decision_reasoning: str | None
    mitre_techniques: tuple[str, ...]
    retrieved_mitre_candidate_ids: tuple[str, ...]
    retrieved_playbook_ids: tuple[str, ...]
    evidence_trail: tuple[Evidence, ...]
    evidence_count: int
    confidence: Confidence
