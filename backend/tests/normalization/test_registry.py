import pytest

from soc_platform.events.domain.source_type import SourceType
from soc_platform.normalization.application.registry import MapperRegistry, UnregisteredMapperError
from soc_platform.normalization.infrastructure.dns_mapper import DnsMapper


class TestMapperRegistry:
    def test_unregistered_source_raises_clear_error(self) -> None:
        registry = MapperRegistry()
        with pytest.raises(UnregisteredMapperError, match="dns"):
            registry.get(SourceType.DNS)

    def test_register_and_get(self) -> None:
        registry = MapperRegistry()
        mapper = DnsMapper()
        registry.register(SourceType.DNS, mapper)
        assert registry.get(SourceType.DNS) is mapper
        assert registry.registered_sources() == [SourceType.DNS]
