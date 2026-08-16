"""`SqlAlchemyIncidentRepository` — the only concrete `IncidentRepository`
(domain/ports.py) in v1. Both write methods (`create_from_agent_run`,
`record_human_approval`) issue every INSERT/UPDATE against the same
session and rely on the caller's `async with session.begin()` (or a single
`session.commit()` at the end) to make each one atomic — matching every
other repository in this codebase (e.g.
`context_engine/infrastructure/repository.py`).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, bindparam, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.incidents.domain.models import (
    AgentRun,
    AgentRunStep,
    FeedbackEvent,
    HumanApproval,
    Incident,
    IncidentDetail,
    IncidentListFilters,
    IncidentSummary,
    MitreHeatmapFilters,
    MitreTechniqueFrequency,
    PersistedDecision,
    PersistedReport,
    PersistedRiskAssessment,
    Validation,
)
from soc_platform.incidents.infrastructure.models import (
    AgentRunModel,
    AgentRunStepModel,
    DecisionModel,
    FeedbackEventModel,
    HumanApprovalModel,
    IncidentModel,
    ReportModel,
    RiskAssessmentModel,
    ValidationModel,
)


class SqlAlchemyIncidentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_from_agent_run(
        self,
        incident: Incident,
        agent_run: AgentRun,
        steps: tuple[AgentRunStep, ...],
        risk_assessment: PersistedRiskAssessment,
        decision: PersistedDecision,
        report: PersistedReport,
    ) -> None:
        # Explicit `flush()` after each parent row, not just `add()` in
        # dependency order — a real bug caught live (not by any unit test,
        # which only used a fake repository): `IncidentModel`/`AgentRunModel`
        # have no ORM-level `relationship()` between them, only a
        # column-level `ForeignKey`, and SQLAlchemy's autoflush ordering
        # across independently-added, unrelated mapper instances isn't
        # guaranteed to respect that — the very first live run raised a
        # real `ForeignKeyViolationError` on `agent_runs.incident_id`
        # because the `incidents` INSERT hadn't actually gone out yet.
        # Flushing each parent before adding what references it removes
        # the ambiguity entirely; the whole method still commits once at
        # the end, so it's still one atomic transaction.
        self._session.add(
            IncidentModel(
                id=incident.id,
                title=incident.title,
                status=incident.status,
                primary_asset_id=incident.primary_asset_id,
                primary_actor_id=incident.primary_actor_id,
                ucso_snapshot=incident.ucso_snapshot,
                preliminary_mitre_candidates=list(incident.preliminary_mitre_candidates),
                created_at=incident.created_at,
                updated_at=incident.updated_at,
                resolved_at=incident.resolved_at,
            )
        )
        await self._session.flush()

        self._session.add(
            AgentRunModel(
                id=agent_run.id,
                incident_id=agent_run.incident_id,
                status=agent_run.status,
                model_used=agent_run.model_used,
                total_tokens=agent_run.total_tokens,
                total_cost_usd=agent_run.total_cost_usd,
                started_at=agent_run.started_at,
                completed_at=agent_run.completed_at,
            )
        )
        await self._session.flush()

        for step in steps:
            self._session.add(
                AgentRunStepModel(
                    id=step.id,
                    agent_run_id=step.agent_run_id,
                    node_name=step.node_name,
                    input_snapshot=step.input_snapshot,
                    output_snapshot=step.output_snapshot,
                    confidence=step.confidence,
                    evidence=list(step.evidence),
                    retrieved_documents=step.retrieved_documents,
                    tokens=step.tokens,
                    cost_usd=step.cost_usd,
                    started_at=step.started_at,
                    completed_at=step.completed_at,
                )
            )
        self._session.add(
            RiskAssessmentModel(
                id=risk_assessment.id,
                incident_id=risk_assessment.incident_id,
                rule_component_score=risk_assessment.rule_component_score,
                llm_component_score=risk_assessment.llm_component_score,
                final_score=risk_assessment.final_score,
                contributing_factors=list(risk_assessment.contributing_factors),
                is_current=risk_assessment.is_current,
                created_at=risk_assessment.created_at,
            )
        )
        self._session.add(
            DecisionModel(
                id=decision.id,
                incident_id=decision.incident_id,
                source=decision.source,
                recommended_action=decision.recommended_action,
                confidence=decision.confidence,
                reasoning=decision.reasoning,
                is_override=decision.is_override,
                created_at=decision.created_at,
            )
        )
        self._session.add(
            ReportModel(
                id=report.id,
                incident_id=report.incident_id,
                agent_run_id=report.agent_run_id,
                content=report.content,
                generated_at=report.generated_at,
            )
        )
        await self._session.commit()

    async def save_validation(self, validation: Validation) -> None:
        self._session.add(
            ValidationModel(
                id=validation.id,
                incident_id=validation.incident_id,
                policy_check_passed=validation.policy_check_passed,
                confidence_check_passed=validation.confidence_check_passed,
                permission_check_passed=validation.permission_check_passed,
                hallucination_check_passed=validation.hallucination_check_passed,
                details=validation.details,
                validated_at=validation.validated_at,
            )
        )
        await self._session.commit()

    async def get_detail(self, incident_id: uuid.UUID) -> IncidentDetail | None:
        incident_row = await self._session.get(IncidentModel, incident_id)
        if incident_row is None:
            return None

        risk_row = (
            await self._session.execute(
                select(RiskAssessmentModel)
                .where(
                    RiskAssessmentModel.incident_id == incident_id,
                    RiskAssessmentModel.is_current,
                )
                .order_by(RiskAssessmentModel.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        decision_row = (
            await self._session.execute(
                select(DecisionModel)
                .where(DecisionModel.incident_id == incident_id)
                .order_by(DecisionModel.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        report_row = (
            await self._session.execute(
                select(ReportModel)
                .where(ReportModel.incident_id == incident_id)
                .order_by(ReportModel.generated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        validation_row = (
            await self._session.execute(
                select(ValidationModel)
                .where(ValidationModel.incident_id == incident_id)
                .order_by(ValidationModel.validated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        step_rows = (
            await self._session.execute(
                select(AgentRunStepModel)
                .join(AgentRunModel, AgentRunModel.id == AgentRunStepModel.agent_run_id)
                .where(AgentRunModel.incident_id == incident_id)
                .order_by(AgentRunStepModel.started_at)
            )
        ).scalars()
        approval_rows = (
            await self._session.execute(
                select(HumanApprovalModel)
                .where(HumanApprovalModel.incident_id == incident_id)
                .order_by(HumanApprovalModel.decided_at)
            )
        ).scalars()

        return IncidentDetail(
            incident=Incident(
                id=incident_row.id,
                title=incident_row.title,
                status=incident_row.status,
                primary_asset_id=incident_row.primary_asset_id,
                primary_actor_id=incident_row.primary_actor_id,
                ucso_snapshot=incident_row.ucso_snapshot,
                preliminary_mitre_candidates=tuple(incident_row.preliminary_mitre_candidates),
                created_at=incident_row.created_at,
                updated_at=incident_row.updated_at,
                resolved_at=incident_row.resolved_at,
            ),
            current_risk_assessment=(
                PersistedRiskAssessment(
                    id=risk_row.id,
                    incident_id=risk_row.incident_id,
                    rule_component_score=risk_row.rule_component_score,
                    llm_component_score=risk_row.llm_component_score,
                    final_score=risk_row.final_score,
                    contributing_factors=tuple(risk_row.contributing_factors),
                    is_current=risk_row.is_current,
                    created_at=risk_row.created_at,
                )
                if risk_row
                else None
            ),
            current_decision=(
                PersistedDecision(
                    id=decision_row.id,
                    incident_id=decision_row.incident_id,
                    source=decision_row.source,
                    recommended_action=decision_row.recommended_action,
                    confidence=decision_row.confidence,
                    reasoning=decision_row.reasoning,
                    is_override=decision_row.is_override,
                    created_at=decision_row.created_at,
                )
                if decision_row
                else None
            ),
            report=(
                PersistedReport(
                    id=report_row.id,
                    incident_id=report_row.incident_id,
                    agent_run_id=report_row.agent_run_id,
                    content=report_row.content,
                    generated_at=report_row.generated_at,
                )
                if report_row
                else None
            ),
            validation=(
                Validation(
                    id=validation_row.id,
                    incident_id=validation_row.incident_id,
                    policy_check_passed=validation_row.policy_check_passed,
                    confidence_check_passed=validation_row.confidence_check_passed,
                    permission_check_passed=validation_row.permission_check_passed,
                    hallucination_check_passed=validation_row.hallucination_check_passed,
                    details=validation_row.details,
                    validated_at=validation_row.validated_at,
                )
                if validation_row
                else None
            ),
            agent_run_steps=tuple(
                AgentRunStep(
                    id=row.id,
                    agent_run_id=row.agent_run_id,
                    node_name=row.node_name,
                    input_snapshot=row.input_snapshot,
                    output_snapshot=row.output_snapshot,
                    confidence=row.confidence,
                    evidence=tuple(row.evidence),
                    retrieved_documents=row.retrieved_documents,
                    tokens=row.tokens,
                    cost_usd=row.cost_usd,
                    started_at=row.started_at,
                    completed_at=row.completed_at,
                )
                for row in step_rows
            ),
            human_approvals=tuple(
                HumanApproval(
                    id=row.id,
                    incident_id=row.incident_id,
                    analyst_id=row.analyst_id,
                    action=row.action,
                    original_recommendation=row.original_recommendation,
                    final_action=row.final_action,
                    reason=row.reason,
                    decided_at=row.decided_at,
                )
                for row in approval_rows
            ),
        )

    async def record_human_approval(
        self, approval: HumanApproval, feedback: FeedbackEvent, new_status: str
    ) -> None:
        # Same "flush the parent before adding what references it" fix as
        # `create_from_agent_run` — `feedback_events.human_approval_id`
        # needs the `human_approvals` row to actually exist first.
        self._session.add(
            HumanApprovalModel(
                id=approval.id,
                incident_id=approval.incident_id,
                analyst_id=approval.analyst_id,
                action=approval.action,
                original_recommendation=approval.original_recommendation,
                final_action=approval.final_action,
                reason=approval.reason,
                decided_at=approval.decided_at,
            )
        )
        await self._session.flush()

        self._session.add(
            FeedbackEventModel(
                id=feedback.id,
                incident_id=feedback.incident_id,
                human_approval_id=feedback.human_approval_id,
                correction=feedback.correction,
                applied_to_knowledge=feedback.applied_to_knowledge,
                applied_at=feedback.applied_at,
                created_at=feedback.created_at,
            )
        )
        incident_row = await self._session.get(IncidentModel, approval.incident_id)
        if incident_row is not None:
            incident_row.status = new_status
        await self._session.commit()

    async def list_incidents(
        self, filters: IncidentListFilters, page: int, page_size: int
    ) -> tuple[tuple[IncidentSummary, ...], int]:
        # "Current" decision per incident — decisions has no `is_current`
        # flag (risk_assessments does), so the latest `created_at` per
        # incident_id stands in for it, same concept M31's `get_detail`
        # already uses via `ORDER BY created_at DESC LIMIT 1`.
        latest_decision = (
            select(
                DecisionModel.incident_id,
                func.max(DecisionModel.created_at).label("max_created_at"),
            )
            .group_by(DecisionModel.incident_id)
            .subquery()
        )

        query = (
            select(IncidentModel, RiskAssessmentModel.final_score, DecisionModel.recommended_action)
            .outerjoin(
                RiskAssessmentModel,
                (RiskAssessmentModel.incident_id == IncidentModel.id)
                & (RiskAssessmentModel.is_current.is_(True)),
            )
            .outerjoin(latest_decision, latest_decision.c.incident_id == IncidentModel.id)
            .outerjoin(
                DecisionModel,
                (DecisionModel.incident_id == latest_decision.c.incident_id)
                & (DecisionModel.created_at == latest_decision.c.max_created_at),
            )
        )

        if filters.status:
            query = query.where(IncidentModel.status == filters.status)
        if filters.min_risk_score is not None:
            query = query.where(RiskAssessmentModel.final_score >= filters.min_risk_score)
        if filters.date_from:
            query = query.where(IncidentModel.created_at >= filters.date_from)
        if filters.date_to:
            query = query.where(IncidentModel.created_at <= filters.date_to)
        if filters.asset_id:
            query = query.where(IncidentModel.primary_asset_id == filters.asset_id)
        if filters.mitre_technique:
            query = query.where(
                IncidentModel.preliminary_mitre_candidates.op("@>")([filters.mitre_technique])
            )

        total = (
            await self._session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()

        page = max(page, 1)
        page_size = max(min(page_size, 100), 1)
        query = query.order_by(IncidentModel.created_at.desc()).offset(
            (page - 1) * page_size
        ).limit(page_size)

        rows = (await self._session.execute(query)).all()
        summaries = tuple(
            IncidentSummary(
                id=incident_row.id,
                title=incident_row.title,
                status=incident_row.status,
                primary_asset_id=incident_row.primary_asset_id,
                risk_score=float(final_score) if final_score is not None else None,
                recommended_action=recommended_action,
                mitre_techniques=tuple(incident_row.preliminary_mitre_candidates),
                created_at=incident_row.created_at,
                updated_at=incident_row.updated_at,
            )
            for incident_row, final_score, recommended_action in rows
        )
        return summaries, total

    # Raw SQL rather than SQLAlchemy Core's `table_valued()` lateral-join
    # API: unnesting a JSONB array (`jsonb_array_elements_text`) is
    # exactly the kind of real, hand-verifiable SQL this codebase has
    # written directly before when the ORM's abstraction would add risk
    # without adding clarity (M31's Numeric-precision migration). Verified
    # against the live database before being wired in here, not guessed.
    # Bind params are explicitly typed (`DateTime(timezone=True)`) rather
    # than relying on `::text`-style casts in the SQL string — M20's own
    # documented gotcha: SQLAlchemy's `text()` parses a literal `::` as an
    # *escaped colon*, not a Postgres cast.
    _PRELIMINARY_HEATMAP_SQL = text(
        """
        SELECT technique_id, COUNT(DISTINCT incidents.id) AS incident_count
        FROM incidents, jsonb_array_elements_text(preliminary_mitre_candidates) AS technique_id
        WHERE (:date_from IS NULL OR incidents.created_at >= :date_from)
          AND (:date_to IS NULL OR incidents.created_at <= :date_to)
        GROUP BY technique_id
        ORDER BY incident_count DESC
        """
    ).bindparams(
        bindparam("date_from", type_=DateTime(timezone=True)),
        bindparam("date_to", type_=DateTime(timezone=True)),
    )

    _AGENT_HEATMAP_SQL = text(
        """
        SELECT technique_id, COUNT(DISTINCT incidents.id) AS incident_count
        FROM incidents
        JOIN reports ON reports.incident_id = incidents.id,
             jsonb_array_elements_text(reports.content -> 'mitre_techniques') AS technique_id
        WHERE (:date_from IS NULL OR incidents.created_at >= :date_from)
          AND (:date_to IS NULL OR incidents.created_at <= :date_to)
        GROUP BY technique_id
        ORDER BY incident_count DESC
        """
    ).bindparams(
        bindparam("date_from", type_=DateTime(timezone=True)),
        bindparam("date_to", type_=DateTime(timezone=True)),
    )

    _TOTAL_INCIDENTS_SQL = text(
        """
        SELECT COUNT(*) FROM incidents
        WHERE (:date_from IS NULL OR created_at >= :date_from)
          AND (:date_to IS NULL OR created_at <= :date_to)
        """
    ).bindparams(
        bindparam("date_from", type_=DateTime(timezone=True)),
        bindparam("date_to", type_=DateTime(timezone=True)),
    )

    async def mitre_heatmap(
        self, filters: MitreHeatmapFilters
    ) -> tuple[tuple[MitreTechniqueFrequency, ...], int]:
        params: dict[str, datetime | None] = {
            "date_from": filters.date_from,
            "date_to": filters.date_to,
        }
        sql = (
            self._AGENT_HEATMAP_SQL
            if filters.mapped_by == "agent"
            else self._PRELIMINARY_HEATMAP_SQL
        )
        rows = (await self._session.execute(sql, params)).all()
        frequencies = tuple(
            MitreTechniqueFrequency(
                technique_id=row.technique_id, incident_count=row.incident_count
            )
            for row in rows
        )
        total_incidents = (
            await self._session.execute(self._TOTAL_INCIDENTS_SQL, params)
        ).scalar_one()
        return frequencies, total_incidents

    async def get_agent_trace(
        self, incident_id: uuid.UUID
    ) -> tuple[tuple[AgentRun, ...], tuple[AgentRunStep, ...]] | None:
        incident_row = await self._session.get(IncidentModel, incident_id)
        if incident_row is None:
            return None

        run_rows = (
            await self._session.execute(
                select(AgentRunModel)
                .where(AgentRunModel.incident_id == incident_id)
                .order_by(AgentRunModel.started_at)
            )
        ).scalars()
        runs = tuple(
            AgentRun(
                id=row.id,
                incident_id=row.incident_id,
                status=row.status,
                model_used=row.model_used,
                total_tokens=row.total_tokens,
                total_cost_usd=row.total_cost_usd,
                started_at=row.started_at,
                completed_at=row.completed_at,
            )
            for row in run_rows
        )

        step_rows = (
            await self._session.execute(
                select(AgentRunStepModel)
                .join(AgentRunModel, AgentRunModel.id == AgentRunStepModel.agent_run_id)
                .where(AgentRunModel.incident_id == incident_id)
                .order_by(AgentRunStepModel.started_at)
            )
        ).scalars()
        steps = tuple(
            AgentRunStep(
                id=row.id,
                agent_run_id=row.agent_run_id,
                node_name=row.node_name,
                input_snapshot=row.input_snapshot,
                output_snapshot=row.output_snapshot,
                confidence=row.confidence,
                evidence=tuple(row.evidence),
                retrieved_documents=row.retrieved_documents,
                tokens=row.tokens,
                cost_usd=row.cost_usd,
                started_at=row.started_at,
                completed_at=row.completed_at,
            )
            for row in step_rows
        )
        return runs, steps
