from datetime import UTC, datetime, timedelta

from soc_platform.events.domain.source_type import SourceType
from soc_platform.normalization.domain.dedup import compute_dedup_key
from soc_platform.normalization.domain.validation import is_timestamp_valid


class TestComputeDedupKey:
    def test_same_inputs_produce_same_key(self) -> None:
        ts = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        a = compute_dedup_key(
            SourceType.AWS_CLOUDTRAIL, "arn:aws:iam::123:user/x", "console_login", ts
        )
        b = compute_dedup_key(
            SourceType.AWS_CLOUDTRAIL, "arn:aws:iam::123:user/x", "console_login", ts
        )
        assert a == b

    def test_is_a_sha256_hex_digest(self) -> None:
        ts = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        key = compute_dedup_key(SourceType.DNS, "1.2.3.4", "dns_query", ts)
        assert len(key) == 64
        assert all(c in "0123456789abcdef" for c in key)

    def test_different_entity_id_produces_different_key(self) -> None:
        ts = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        a = compute_dedup_key(SourceType.DNS, "1.2.3.4", "dns_query", ts)
        b = compute_dedup_key(SourceType.DNS, "5.6.7.8", "dns_query", ts)
        assert a != b

    def test_different_source_type_produces_different_key(self) -> None:
        ts = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        a = compute_dedup_key(SourceType.DNS, "x", "y", ts)
        b = compute_dedup_key(SourceType.FIREWALL, "x", "y", ts)
        assert a != b

    def test_sub_second_timestamps_bucket_to_the_same_key(self) -> None:
        base = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        a = compute_dedup_key(SourceType.DNS, "x", "y", base.replace(microsecond=100_000))
        b = compute_dedup_key(SourceType.DNS, "x", "y", base.replace(microsecond=900_000))
        assert a == b, "same 1-second bucket must dedup together"

    def test_different_second_produces_different_key(self) -> None:
        base = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        a = compute_dedup_key(SourceType.DNS, "x", "y", base)
        b = compute_dedup_key(SourceType.DNS, "x", "y", base + timedelta(seconds=1))
        assert a != b


class TestIsTimestampValid:
    def test_past_timestamp_is_valid(self) -> None:
        now = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        assert is_timestamp_valid(now - timedelta(days=1), now=now) is True

    def test_far_future_timestamp_is_invalid(self) -> None:
        now = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        assert is_timestamp_valid(now + timedelta(hours=1), now=now) is False

    def test_within_clock_skew_tolerance_is_valid(self) -> None:
        now = datetime(2026, 8, 7, 12, 0, 0, tzinfo=UTC)
        assert is_timestamp_valid(now + timedelta(minutes=2), now=now) is True
