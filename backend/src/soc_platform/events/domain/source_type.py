"""The 8 v1 sources, exactly as fixed in docs/architecture/03-event-schemas.md §1
and docs/architecture/07-kafka-api-contract.md §1's topic map. This enum is the
single place those two docs' source-name lists are allowed to be typed out —
every other reference to "which sources exist" should import this rather than
re-typing the list, so the two can never silently drift apart.
"""

from __future__ import annotations

from enum import StrEnum


class SourceType(StrEnum):
    AWS_CLOUDTRAIL = "aws_cloudtrail"
    AZURE_ACTIVITY = "azure_activity"
    GCP_AUDIT = "gcp_audit"
    WINDOWS_EVENT = "windows_event"
    LINUX_SYSLOG = "linux_syslog"
    FIREWALL = "firewall"
    VPN = "vpn"
    DNS = "dns"

    @property
    def topic_name(self) -> str:
        """Matches docs/architecture/07-kafka-api-contract.md §1 exactly:
        `raw.<source_type>`, one topic per source."""
        return f"raw.{self.value}"
