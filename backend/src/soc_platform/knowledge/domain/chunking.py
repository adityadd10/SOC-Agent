"""The chunking rule fixed in docs/architecture/06-qdrant-design.md §3:
fixed-size, ~400-token chunks with ~50-token overlap. Not section-aware, not
semantic — "a deterministic, simple rule is the right amount of engineering
for v1's document volume."

`token` is approximated as `word` here — a real tokenizer (BGE's own,
`sentence-transformers`, `tiktoken`, ...) would give an exact count, but the
design doc's own "~400" already signals approximate, and pulling in a
tokenizer dependency just to count words more precisely isn't worth it at
this document volume. Pure function, no I/O — independently testable
without any embedding model at all.
"""

from __future__ import annotations

CHUNK_SIZE_WORDS = 400
CHUNK_OVERLAP_WORDS = 50


def chunk_text(
    text: str,
    *,
    chunk_size: int = CHUNK_SIZE_WORDS,
    overlap: int = CHUNK_OVERLAP_WORDS,
) -> list[str]:
    if chunk_size <= overlap:
        raise ValueError(f"chunk_size ({chunk_size}) must be greater than overlap ({overlap})")

    words = text.split()
    if not words:
        return []

    stride = chunk_size - overlap
    chunks = []
    for start in range(0, len(words), stride):
        chunk_words = words[start : start + chunk_size]
        if not chunk_words:
            break
        chunks.append(" ".join(chunk_words))
        if start + chunk_size >= len(words):
            break
    return chunks
