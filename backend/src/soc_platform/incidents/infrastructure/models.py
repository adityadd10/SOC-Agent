"""SQLAlchemy ORM models for `incidents`, `agent_runs`, `agent_run_steps`,
`risk_assessments`, `decisions`, `reports`, `validations`,
`human_approvals`, `feedback_events` — exactly as specified in
docs/architecture/04-postgres-schema.md §3 (Module M31). Imported by
`alembic/env.py` so `Base.metadata` sees them.

**Deliberately excludes `incident_events` and `analyst_notes`** — this
module's use cases (`PersistAgentRunUseCase`, the approve/override
endpoint) never write either: `incident_events` would need per-event
`role` classification this module's stated scope ("policy/confidence/
permission checks, approve/override endpoint") never asked for, and
`analyst_notes` needs a free-text notes field the approve endpoint doesn't
expose. Both real M4 §3 tables, both honestly deferred to whichever future
module actually writes them — not forgotten, not faked.

**A real bug caught live, not by any unit test** (those all use a fake
repository, never touching real `Base.metadata`): `IncidentModel.
primary_asset_id`/`primary_actor_id` below reference `ForeignKey("assets.id")`/
`ForeignKey("users.id")` — string references SQLAlchemy resolves lazily,
the first time any mapper needs to sort tables by FK dependency, against
whichever tables have actually been *registered* on `Base.metadata` in
this process so far. `context_engine.infrastructure.models` (where
`AssetModel`/`UserModel` actually live) was never imported anywhere in the
FastAPI app's own import graph — `platform_core/app.py` only imports
routers, and no router before this module ever needed `context_engine`'s
ORM models directly. The first real `POST /approve` request against the
live server raised `NoReferencedTableError: ... could not find table
'assets'` — a demo script validating the same code path *passed* only by
coincidence, because it happened to also import `context_engine.
infrastructure.repository` for an unrelated reason (building a UCSO).
Fixed at the actual source of the dependency, not by patching every
possible caller: whichever module *declares* a cross-module FK imports the
referenced module's models for registration, so `Base.metadata` is
complete regardless of which composition root (FastAPI app, a worker, a
test) happens to import `incidents.infrastructure.models` first.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from soc_platform.context_engine.infrastructure import (
    models as _context_engine_models,  # noqa: F401 — see module docstring
)
from soc_platform.platform_core.db import Base

# M4 §3 specifies `timestamptz` for every timestamp column — see
# events/infrastructure/models.py's identical note.
_TZ = DateTime(timezone=True)

# Bare `Numeric` (no precision/scale) stores a Python float's exact binary
# value's decimal expansion verbatim (`0.6999999999999999555910790149937...`
# for a real `Confidence(0.7)`, confirmed live) — every agent-produced
# confidence/score in this codebase already comes from a value object with
# a fixed, known range (`Confidence` is [0, 1], `RiskScore` is [0, 100]), so
# these are genuine domain constraints, not arbitrary precision choices.
_CONFIDENCE = Numeric(5, 4)  # 0.0000-1.0000
_SCORE = Numeric(6, 2)  # 0.00-100.00
_COST_USD = Numeric(10, 4)


class IncidentModel(Base):
    __tablename__ = "incidents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    title: Mapped[str] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(nullable=False)
    primary_asset_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("assets.id"), nullable=True
    )
    primary_actor_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("users.id"), nullable=True
    )
    ucso_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    preliminary_mitre_candidates: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        _TZ, server_default=func.now(), onupdate=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(_TZ, nullable=True)

    __table_args__ = (
        Index("ix_incidents_status", "status"),
        Index("ix_incidents_created_at", "created_at"),
        Index(
            "ix_incidents_preliminary_mitre_candidates_gin",
            "preliminary_mitre_candidates",
            postgresql_using="gin",
        ),
    )


class AgentRunModel(Base):
    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(nullable=False)
    model_used: Mapped[str] = mapped_column(nullable=False)
    total_tokens: Mapped[int] = mapped_column(nullable=False, default=0)
    total_cost_usd: Mapped[float] = mapped_column(_COST_USD, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(_TZ, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(_TZ, nullable=True)


class AgentRunStepModel(Base):
    __tablename__ = "agent_run_steps"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    agent_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_runs.id"), nullable=False
    )
    node_name: Mapped[str] = mapped_column(nullable=False)
    input_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    output_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    confidence: Mapped[float | None] = mapped_column(_CONFIDENCE, nullable=True)
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    retrieved_documents: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    tokens: Mapped[int | None] = mapped_column(nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(_COST_USD, nullable=True)
    started_at: Mapped[datetime] = mapped_column(_TZ, nullable=False)
    completed_at: Mapped[datetime] = mapped_column(_TZ, nullable=False)

    __table_args__ = (Index("ix_agent_run_steps_run_started", "agent_run_id", "started_at"),)


class RiskAssessmentModel(Base):
    __tablename__ = "risk_assessments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False
    )
    rule_component_score: Mapped[float] = mapped_column(_SCORE, nullable=False)
    llm_component_score: Mapped[float | None] = mapped_column(_SCORE, nullable=True)
    final_score: Mapped[float] = mapped_column(_SCORE, nullable=False)
    contributing_factors: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)


class DecisionModel(Base):
    __tablename__ = "decisions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False
    )
    source: Mapped[str] = mapped_column(nullable=False)
    recommended_action: Mapped[str] = mapped_column(nullable=False)
    confidence: Mapped[float | None] = mapped_column(_CONFIDENCE, nullable=True)
    reasoning: Mapped[str] = mapped_column(nullable=False)
    is_override: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)


class ReportModel(Base):
    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False
    )
    agent_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_runs.id"), nullable=False
    )
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)


class ValidationModel(Base):
    __tablename__ = "validations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False
    )
    policy_check_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    confidence_check_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    permission_check_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    hallucination_check_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    validated_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)


class HumanApprovalModel(Base):
    __tablename__ = "human_approvals"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False
    )
    analyst_id: Mapped[str] = mapped_column(nullable=False)
    action: Mapped[str] = mapped_column(nullable=False)
    original_recommendation: Mapped[str] = mapped_column(nullable=False)
    final_action: Mapped[str] = mapped_column(nullable=False)
    reason: Mapped[str | None] = mapped_column(nullable=True)
    decided_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)


class FeedbackEventModel(Base):
    __tablename__ = "feedback_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False
    )
    human_approval_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("human_approvals.id"), nullable=False
    )
    correction: Mapped[dict] = mapped_column(JSONB, nullable=False)
    applied_to_knowledge: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    applied_at: Mapped[datetime | None] = mapped_column(_TZ, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)
