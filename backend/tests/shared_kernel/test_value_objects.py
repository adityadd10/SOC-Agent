"""Pure unit tests — no DB, no network, no fixtures beyond the objects under
test. Matches docs/architecture/02-folder-structure.md §5: this file must never
need Kafka/Postgres/anything else to pass.
"""

import pytest

from soc_platform.shared_kernel.domain.value_objects import (
    Confidence,
    DomainValueError,
    EntityRef,
    Evidence,
    MitreTechniqueId,
    RiskBand,
    RiskScore,
)


class TestConfidence:
    def test_accepts_boundary_values(self) -> None:
        assert Confidence(0.0).value == 0.0
        assert Confidence(1.0).value == 1.0

    @pytest.mark.parametrize("bad", [-0.01, 1.01, 5.0, -1.0])
    def test_rejects_out_of_range(self, bad: float) -> None:
        with pytest.raises(DomainValueError):
            Confidence(bad)

    def test_is_high_threshold(self) -> None:
        assert Confidence(0.75).is_high
        assert Confidence(0.9).is_high
        assert not Confidence(0.74).is_high


class TestRiskScore:
    @pytest.mark.parametrize(
        ("value", "expected_band"),
        [
            (0, RiskBand.LOW),
            (24.9, RiskBand.LOW),
            (25, RiskBand.MEDIUM),
            (54.9, RiskBand.MEDIUM),
            (55, RiskBand.HIGH),
            (79.9, RiskBand.HIGH),
            (80, RiskBand.CRITICAL),
            (100, RiskBand.CRITICAL),
        ],
    )
    def test_band_thresholds(self, value: float, expected_band: RiskBand) -> None:
        assert RiskScore(value).band == expected_band

    def test_rejects_out_of_range(self) -> None:
        with pytest.raises(DomainValueError):
            RiskScore(100.1)
        with pytest.raises(DomainValueError):
            RiskScore(-0.1)


class TestMitreTechniqueId:
    @pytest.mark.parametrize("valid", ["T1078", "T1078.004", "T1595", "T1595.002"])
    def test_accepts_valid_ids(self, valid: str) -> None:
        assert MitreTechniqueId(valid).id == valid

    @pytest.mark.parametrize("invalid", ["1078", "T107", "TX078", "T1078.4", "t1078", ""])
    def test_rejects_malformed_ids(self, invalid: str) -> None:
        with pytest.raises(DomainValueError):
            MitreTechniqueId(invalid)


class TestEntityRef:
    def test_requires_both_fields(self) -> None:
        with pytest.raises(DomainValueError):
            EntityRef(entity_type="", entity_id="acct-prod-billing")
        with pytest.raises(DomainValueError):
            EntityRef(entity_type="asset", entity_id="")

    def test_valid_ref(self) -> None:
        ref = EntityRef(entity_type="asset", entity_id="acct-prod-billing")
        assert ref.entity_type == "asset"
        assert ref.entity_id == "acct-prod-billing"


class TestEvidence:
    def test_requires_non_empty_description(self) -> None:
        with pytest.raises(DomainValueError):
            Evidence(description="   ", source=None, confidence=Confidence(0.8))

    def test_valid_evidence_with_source(self) -> None:
        ref = EntityRef(entity_type="asset", entity_id="acct-prod-billing")
        evidence = Evidence(
            description="Login from unusual GeoIP location",
            source=ref,
            confidence=Confidence(0.82),
        )
        assert evidence.source == ref
        assert evidence.confidence.is_high
