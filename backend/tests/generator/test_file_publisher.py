import json
from pathlib import Path

import pytest

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.infrastructure.file_publisher import FileRawEventPublisher


def _event(source: SourceType, seq: int) -> RawEvent:
    return RawEvent(
        source_type=source,
        raw_payload={"seq": seq},
        ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
    )


class TestFileRawEventPublisher:
    async def test_writes_one_jsonl_line_per_event(self, tmp_path: Path) -> None:
        with FileRawEventPublisher(tmp_path) as publisher:
            for i in range(5):
                await publisher.publish(_event(SourceType.DNS, i))

        lines = (tmp_path / "dns.jsonl").read_text().splitlines()
        assert len(lines) == 5
        for i, line in enumerate(lines):
            record = json.loads(line)
            assert record["raw_payload"]["seq"] == i
            assert record["source_type"] == "dns"

    async def test_separate_sources_go_to_separate_files(self, tmp_path: Path) -> None:
        with FileRawEventPublisher(tmp_path) as publisher:
            await publisher.publish(_event(SourceType.DNS, 0))
            await publisher.publish(_event(SourceType.FIREWALL, 0))
            await publisher.publish(_event(SourceType.DNS, 1))

        assert len(list((tmp_path / "dns.jsonl").read_text().splitlines())) == 2
        assert len(list((tmp_path / "firewall.jsonl").read_text().splitlines())) == 1

    async def test_creates_output_dir_if_missing(self, tmp_path: Path) -> None:
        nested = tmp_path / "does" / "not" / "exist"
        with FileRawEventPublisher(nested) as publisher:
            await publisher.publish(_event(SourceType.VPN, 0))
        assert (nested / "vpn.jsonl").exists()

    async def test_appends_across_separate_publisher_instances(self, tmp_path: Path) -> None:
        with FileRawEventPublisher(tmp_path) as publisher:
            await publisher.publish(_event(SourceType.DNS, 0))
        with FileRawEventPublisher(tmp_path) as publisher:
            await publisher.publish(_event(SourceType.DNS, 1))

        lines = (tmp_path / "dns.jsonl").read_text().splitlines()
        assert len(lines) == 2

    async def test_requires_context_manager_usage(self, tmp_path: Path) -> None:
        # publish() before __enter__ should fail loudly (the output dir was
        # never created) rather than silently doing nothing.
        publisher = FileRawEventPublisher(tmp_path / "never_entered")
        with pytest.raises(FileNotFoundError):
            await publisher.publish(_event(SourceType.DNS, 0))
