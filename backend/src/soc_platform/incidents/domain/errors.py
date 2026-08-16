from __future__ import annotations

import uuid


class IncidentNotFoundError(Exception):
    """Raised by `RecordHumanApprovalUseCase` (and the router that calls
    it) when the incident id in the request doesn't exist — the router
    turns this into a real 404, not a default/placeholder response.
    """

    def __init__(self, incident_id: uuid.UUID) -> None:
        super().__init__(f"No incident found with id {incident_id}")
        self.incident_id = incident_id
