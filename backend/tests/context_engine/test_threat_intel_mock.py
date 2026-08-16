from __future__ import annotations

from soc_platform.context_engine.domain.models import IpReputation
from soc_platform.context_engine.infrastructure.threat_intel_mock import MockThreatIntelService
from soc_platform.generator.infrastructure.fixtures import (
    C2_DESTINATIONS,
    MALICIOUS_DOMAINS,
    NORMAL_DOMAINS,
    SUSPICIOUS_IP_BY_COUNTRY,
)


class TestMockThreatIntelService:
    async def test_c2_destination_ip_is_malicious(self) -> None:
        service = MockThreatIntelService()
        ip = C2_DESTINATIONS[0][0]
        result = await service.lookup(ip)
        assert result.ip_reputation == IpReputation.MALICIOUS
        assert result.known_malicious is True
        assert result.sources

    async def test_suspicious_country_ip_is_malicious(self) -> None:
        service = MockThreatIntelService()
        ip = next(iter(SUSPICIOUS_IP_BY_COUNTRY.values()))
        result = await service.lookup(ip)
        assert result.ip_reputation == IpReputation.MALICIOUS

    async def test_malicious_domain_is_malicious(self) -> None:
        service = MockThreatIntelService()
        result = await service.lookup(MALICIOUS_DOMAINS[0])
        assert result.ip_reputation == IpReputation.MALICIOUS
        assert result.known_malicious is True

    async def test_normal_domain_is_clean(self) -> None:
        service = MockThreatIntelService()
        result = await service.lookup(NORMAL_DOMAINS[0])
        assert result.ip_reputation == IpReputation.CLEAN
        assert result.known_malicious is False

    async def test_unknown_indicator_is_unknown_not_an_error(self) -> None:
        service = MockThreatIntelService()
        result = await service.lookup("203.0.113.99")
        assert result.ip_reputation == IpReputation.UNKNOWN
        assert result.known_malicious is False
        assert result.sources == ()
