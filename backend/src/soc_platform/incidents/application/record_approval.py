"""`RecordHumanApprovalUseCase` — the use case behind `POST /api/v1/
incidents/{id}/approve` (docs/architecture/07-kafka-api-contract.md §4).
Writes `human_approvals` + `feedback_events` and transitions the
incident's `status`, all in the one atomic write
`IncidentRepository.record_human_approval()` performs.

`feedback_events.applied_to_knowledge` is always `False` here — the actual
Memory Manager write-back CLAUDE.md's "every analyst override feeds back
into knowledge" rule describes is a future module's job (whichever one
first has a real reason to write corrections into Qdrant/Neo4j); this use
case's job is only to durably record that a correction happened, which is
itself the precondition that write-back needs, not the write-back itself.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from soc_platform.incidents.domain.errors import IncidentNotFoundError
from soc_platform.incidents.domain.models import FeedbackEvent, HumanApproval, IncidentSummary
from soc_platform.incidents.domain.ports import IncidentEventPublisher, IncidentRepository

# `POST .../approve`'s body per M7 §4: `{action: approve|override|escalate|reject, ...}`.
_VALID_ACTIONS = ("approve", "override", "escalate", "reject")

# What each analyst action resolves the incident's own status to.
_STATUS_BY_ACTION = {
    "approve": "resolved",
    "override": "resolved",
    "escalate": "escalated",
    "reject": "closed",
}


class InvalidApprovalActionError(ValueError):
    def __init__(self, action: str) -> None:
        super().__init__(f"'{action}' is not one of {_VALID_ACTIONS}")


class RecordHumanApprovalUseCase:
    def __init__(
        self, repository: IncidentRepository, publisher: IncidentEventPublisher | None = None
    ) -> None:
        self._repository = repository
        self._publisher = publisher

    async def approve(
        self,
        incident_id: uuid.UUID,
        analyst_id: str,
        action: str,
        reason: str | None,
    ) -> HumanApproval:
        if action not in _VALID_ACTIONS:
            raise InvalidApprovalActionError(action)

        detail = await self._repository.get_detail(incident_id)
        if detail is None:
            raise IncidentNotFoundError(incident_id)

        original_recommendation = (
            detail.current_decision.recommended_action
            if detail.current_decision
            else "no decision on record"
        )
        # "approve" ratifies the agent's own recommendation; every other
        # action (override/escalate/reject) is the analyst's own verb
        # becoming the final outcome — the body's shape (M7 §4) has no
        # separate "what I'd have recommended instead" field.
        final_action = original_recommendation if action == "approve" else action
        is_override = action != "approve"

        approval = HumanApproval(
            id=uuid.uuid4(),
            incident_id=incident_id,
            analyst_id=analyst_id,
            action=action,
            original_recommendation=original_recommendation,
            final_action=final_action,
            reason=reason,
            decided_at=datetime.now(UTC),
        )
        feedback = FeedbackEvent(
            id=uuid.uuid4(),
            incident_id=incident_id,
            human_approval_id=approval.id,
            correction={
                "original_recommendation": original_recommendation,
                "final_action": final_action,
                "is_override": is_override,
                "reason": reason,
            },
            applied_to_knowledge=False,
            created_at=datetime.now(UTC),
        )

        new_status = _STATUS_BY_ACTION[action]
        await self._repository.record_human_approval(approval, feedback, new_status)

        if self._publisher is not None:
            incident = detail.incident
            await self._publisher.publish(
                IncidentSummary(
                    id=incident.id,
                    title=incident.title,
                    status=new_status,
                    primary_asset_id=incident.primary_asset_id,
                    risk_score=(
                        detail.current_risk_assessment.final_score
                        if detail.current_risk_assessment
                        else None
                    ),
                    recommended_action=final_action,
                    mitre_techniques=incident.preliminary_mitre_candidates,
                    created_at=incident.created_at,
                    updated_at=datetime.now(UTC),
                )
            )

        return approval
