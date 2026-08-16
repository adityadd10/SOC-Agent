from __future__ import annotations

import pytest

from soc_platform.knowledge.domain.chunking import chunk_text


class TestChunkText:
    def test_empty_text_produces_no_chunks(self) -> None:
        assert chunk_text("") == []
        assert chunk_text("   ") == []

    def test_short_text_produces_one_chunk(self) -> None:
        text = "word " * 50
        chunks = chunk_text(text)
        assert len(chunks) == 1
        assert chunks[0].split() == text.split()

    def test_long_text_is_split_with_overlap(self) -> None:
        words = [f"w{i}" for i in range(1000)]
        text = " ".join(words)

        chunks = chunk_text(text, chunk_size=400, overlap=50)

        assert len(chunks) > 1
        first_words = chunks[0].split()
        second_words = chunks[1].split()
        assert len(first_words) == 400
        # Overlap: the last 50 words of chunk 0 are the first 50 of chunk 1.
        assert first_words[-50:] == second_words[:50]

    def test_every_word_is_covered_at_least_once(self) -> None:
        words = [f"w{i}" for i in range(1000)]
        text = " ".join(words)

        chunks = chunk_text(text, chunk_size=400, overlap=50)
        covered = set()
        for chunk in chunks:
            covered.update(chunk.split())

        assert covered == set(words)

    def test_rejects_overlap_not_smaller_than_chunk_size(self) -> None:
        with pytest.raises(ValueError):
            chunk_text("some text", chunk_size=50, overlap=50)
