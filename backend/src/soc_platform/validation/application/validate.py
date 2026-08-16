"""`ValidateAgentOutputUseCase` — runs all four Layer 7 checks
(`checkers.py`) against one completed `AgentState` and assembles the
result into `incidents.domain.Validation` (M4 §3's `validations` table
shape). Pure orchestration, no I/O — `incidents/application/
persist_agent_run.py` is the composition root that actually persists the
result this use case returns.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.incidents.domain.models import Validation
from soc_platform.validation.application.checkers import (
    check_confidence,
    check_grounding,
    check_permission,
    check_policy,
)


class ValidateAgentOutputUseCase:
    def validate(self, incident_id: uuid.UUID, state: AgentState) -> Validation:
        ucso = state["ucso"]
        decision = state.get("decision")
        mitre_mapping = state.get("mitre_mapping")
        report = state.get("report")

        policy_passed, policy_detail = check_policy(ucso, decision)
        confidence_passed, confidence_detail = check_confidence(decision)
        permission_passed, permission_detail = check_permission(ucso, decision)
        grounding_passed, grounding_detail = check_grounding(
            ucso, mitre_mapping, decision, report
        )

        return Validation(
            id=uuid.uuid4(),
            incident_id=incident_id,
            policy_check_passed=policy_passed,
            confidence_check_passed=confidence_passed,
            permission_check_passed=permission_passed,
            hallucination_check_passed=grounding_passed,
            details={
                "policy": policy_detail,
                "confidence": confidence_detail,
                "permission": permission_detail,
                "hallucination": grounding_detail,
            },
            validated_at=datetime.now(UTC),
        )
