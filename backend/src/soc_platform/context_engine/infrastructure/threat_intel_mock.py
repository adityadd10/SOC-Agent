"""The only concrete `ThreatIntelService` (domain/ports.py) in v1 — a mocked
feed (docs/architecture/01-system-architecture.md §6's "mocked feeds in v1"
decision), built from `generator/infrastructure/fixtures.py`'s own
known-bad indicators (`C2_DESTINATIONS`, `MALICIOUS_DOMAINS`,
`SUSPICIOUS_IP_BY_COUNTRY`) rather than a second, independent bad-indicator
list — the same "derive from the generator's fixtures, don't retype them"
discipline Module M18 used for the asset/user directory.

This is also where `firewall_mapper.py`/`dns_mapper.py`'s explicitly deferred
"no hardcoded known-bad IP/domain list — that's Layer 4/M19's job" promise
actually gets kept.
"""

from __future__ import annotations

from datetime import UTC, datetime

from soc_platform.context_engine.domain.models import IpReputation, ThreatIntelContext
from soc_platform.generator.infrastructure.fixtures import (
    C2_DESTINATIONS,
    MALICIOUS_DOMAINS,
    NORMAL_DOMAINS,
    SUSPICIOUS_IP_BY_COUNTRY,
)

_MALICIOUS_INDICATORS: frozenset[str] = frozenset(
    {ip for ip, _port, _desc in C2_DESTINATIONS}
    | set(SUSPICIOUS_IP_BY_COUNTRY.values())
    | set(MALICIOUS_DOMAINS)
)
_CLEAN_INDICATORS: frozenset[str] = frozenset(NORMAL_DOMAINS)

_SOURCE_NAME = "mock-feed-v1"


class MockThreatIntelService:
    async def lookup(self, indicator: str) -> ThreatIntelContext:
        if indicator in _MALICIOUS_INDICATORS:
            return ThreatIntelContext(
                ip_reputation=IpReputation.MALICIOUS,
                known_malicious=True,
                sources=(_SOURCE_NAME,),
                last_seen=datetime.now(UTC),
            )
        if indicator in _CLEAN_INDICATORS:
            return ThreatIntelContext(
                ip_reputation=IpReputation.CLEAN,
                known_malicious=False,
                sources=(_SOURCE_NAME,),
                last_seen=None,
            )
        # Not on the mock feed either way — a real, meaningful answer
        # (domain/ports.py's ThreatIntelService docstring), not an error.
        return ThreatIntelContext(
            ip_reputation=IpReputation.UNKNOWN,
            known_malicious=False,
            sources=(),
            last_seen=None,
        )
