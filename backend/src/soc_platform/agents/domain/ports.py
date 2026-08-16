"""`LlmClient` — the Protocol every node that needs Gemma reasoning depends
on, never the concrete `google-genai` SDK directly (same dependency-inversion
rule `knowledge/domain/ports.py`'s `EmbeddingService`/`VectorStore` already
established for Qdrant/BGE). `agents/infrastructure/gemma_client.py::GemmaClient`
is the only implementation.

M24 defined only `generate()` and left JSON parsing to each calling node,
reasoning that "different nodes will want different response shapes." M25
(Parser Agent, the first real caller) revises that: JSON output isn't a
per-node parsing choice, it's a real Gemini API request mode
(`GenerateContentConfig(response_mime_type="application/json")`, confirmed
live against Gemma) — every structured-extraction node wants the model to
actually honor a JSON-only response, not just be *asked* to via prompt text
and hope. So `generate_json()` is a first-class port method, backed by that
real request mode, not string-parsing bolted onto `generate()`'s output
after the fact.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Real token counts from one `generate()`/`generate_json()` call's
    underlying API response (`GenerateContentResponseUsageMetadata`,
    confirmed live against the real `google-genai` SDK) — added in Module
    M36, the first module with a real reason to read it (the evaluation
    harness's "cost" metric). Not part of the `LlmClient` Protocol itself:
    every node calls `generate()`/`generate_json()` exactly as before,
    unaware usage tracking exists — `GemmaClient.last_usage` is a side
    channel a caller can read *after* a call, not a widened return type
    that would have rippled through every node's call site for a concern
    only the evaluation harness (and no agent node) actually needs.
    """

    prompt_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


class LlmResponseError(RuntimeError):
    """Raised by `generate_json()` when the model's response isn't valid
    JSON (or isn't a JSON object) even in JSON-only response mode — rare
    given `response_mime_type="application/json"`, but not impossible, and
    callers need a specific type to catch and gracefully degrade on rather
    than a bare `json.JSONDecodeError` leaking out of a port implementation.
    """


class LlmClient(Protocol):
    async def generate(self, prompt: str, *, system_instruction: str | None = None) -> str:
        """Returns the model's raw text completion."""
        ...

    async def generate_json(self, prompt: str, *, system_instruction: str | None = None) -> dict:
        """Returns the model's response parsed as a JSON object, using the
        API's own JSON response mode. Raises `LlmResponseError` if the
        response isn't valid JSON or isn't an object (e.g. a bare JSON
        array) — never returns a partial or best-effort parse."""
        ...
