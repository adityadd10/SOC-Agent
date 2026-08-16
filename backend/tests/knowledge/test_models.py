from __future__ import annotations

import pytest

from soc_platform.knowledge.domain.models import DocType, DocumentChunk, SourceDocument
from soc_platform.shared_kernel.domain.value_objects import DomainValueError


class TestSourceDocument:
    def test_rejects_empty_doc_id(self) -> None:
        with pytest.raises(DomainValueError):
            SourceDocument(doc_id="", doc_type=DocType.PLAYBOOK, title="t", content="c")

    def test_rejects_empty_content(self) -> None:
        with pytest.raises(DomainValueError):
            SourceDocument(doc_id="d1", doc_type=DocType.PLAYBOOK, title="t", content="   ")


class TestDocumentChunk:
    def _chunk(self, **overrides) -> DocumentChunk:
        defaults = dict(
            doc_id="doc-1",
            doc_type=DocType.PLAYBOOK,
            title="Title",
            chunk_index=0,
            chunk_text="some chunk text",
            source_ref="doc-1",
        )
        defaults.update(overrides)
        return DocumentChunk(**defaults)

    def test_point_id_is_deterministic(self) -> None:
        assert self._chunk().point_id() == self._chunk().point_id()

    def test_point_id_differs_by_chunk_index(self) -> None:
        assert self._chunk(chunk_index=0).point_id() != self._chunk(chunk_index=1).point_id()

    def test_point_id_differs_by_doc_id(self) -> None:
        assert self._chunk(doc_id="doc-1").point_id() != self._chunk(doc_id="doc-2").point_id()

    def test_point_id_is_a_valid_uuid_string(self) -> None:
        import uuid

        uuid.UUID(self._chunk().point_id())  # must not raise

    def test_payload_matches_qdrant_design_schema(self) -> None:
        chunk = self._chunk(mitre_techniques=("T1078",))
        payload = chunk.payload()
        assert set(payload.keys()) == {
            "doc_id",
            "doc_type",
            "title",
            "chunk_index",
            "chunk_text",
            "source_ref",
            "mitre_techniques",
            "is_active",
            "version",
        }
        assert payload["doc_type"] == "playbook"
        assert payload["mitre_techniques"] == ["T1078"]
