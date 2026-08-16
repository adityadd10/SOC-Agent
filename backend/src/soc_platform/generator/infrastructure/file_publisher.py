"""A second `RawEventPublisher` (domain/ports.py) implementation, alongside
Kafka. Exists specifically for Module M15's bulk dataset generation —
docs/architecture/01-system-architecture.md §6 already drew this distinction:
"the generator produces the full dataset; the live demo path runs a curated
subset [through Kafka]." Writing 100k+ events through a single-broker,
3-partition dev Kafka topic just to immediately consume them all back out
would be the wrong tool for "produce a dataset," even though it's the right
tool for "demonstrate the streaming pipeline" (which M12-M14's live-Kafka
validation already proved works).

One JSONL file per source, at `<output_dir>/<source_type>.jsonl` — append-only,
matching the `data/generated/` directory M0 already reserved for this.
"""

from __future__ import annotations

import json
from pathlib import Path

from soc_platform.events.domain.raw_event import RawEvent


class FileRawEventPublisher:
    def __init__(self, output_dir: Path) -> None:
        self._output_dir = output_dir
        self._files: dict[str, object] = {}

    def __enter__(self) -> FileRawEventPublisher:
        self._output_dir.mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, *exc_info: object) -> None:
        for handle in self._files.values():
            handle.close()  # type: ignore[attr-defined]
        self._files.clear()

    async def publish(self, event: RawEvent) -> None:
        source = event.source_type.value
        handle = self._files.get(source)
        if handle is None:
            path = self._output_dir / f"{source}.jsonl"
            handle = path.open("a", encoding="utf-8")
            self._files[source] = handle
        handle.write(json.dumps(event.to_envelope_dict()))  # type: ignore[attr-defined]
        handle.write("\n")  # type: ignore[attr-defined]
