"""category_uid/class_uid pairs, fetched from the real OCSF schema
(schema.ocsf.io, v1.5.0) during Module M16 — not invented, per
docs/architecture/03-event-schemas.md §3's explicit deferral ("exact numeric
class_uid/category_uid constants will be pinned against the official OCSF
schema registry during Module M16 implementation"). Only the
category/class pairs this project's 8 sources actually need are listed here
— OCSF defines dozens more, matching M1's "pragmatic OCSF subset" decision.

Each entry is (category_name, category_uid, class_name, class_uid).
"""

from __future__ import annotations

from typing import NamedTuple


class OcsfClass(NamedTuple):
    category: str
    category_uid: int
    class_name: str
    class_uid: int


AUTHENTICATION = OcsfClass("Identity & Access Management", 3, "Authentication", 3002)
ACCOUNT_CHANGE = OcsfClass("Identity & Access Management", 3, "Account Change", 3001)
USER_ACCESS_MANAGEMENT = OcsfClass(
    "Identity & Access Management", 3, "User Access Management", 3005
)
GROUP_MANAGEMENT = OcsfClass("Identity & Access Management", 3, "Group Management", 3006)
AUTHORIZE_SESSION = OcsfClass("Identity & Access Management", 3, "Authorize Session", 3003)

NETWORK_ACTIVITY = OcsfClass("Network Activity", 4, "Network Activity", 4001)
DNS_ACTIVITY = OcsfClass("Network Activity", 4, "DNS Activity", 4003)
TUNNEL_ACTIVITY = OcsfClass("Network Activity", 4, "Tunnel Activity", 4014)

PROCESS_ACTIVITY = OcsfClass("System Activity", 1, "Process Activity", 1007)
SCHEDULED_JOB_ACTIVITY = OcsfClass("System Activity", 1, "Scheduled Job Activity", 1006)
EVENT_LOG_ACTIVITY = OcsfClass("System Activity", 1, "Event Log Activity", 1008)

API_ACTIVITY = OcsfClass("Application Activity", 6, "API Activity", 6003)
