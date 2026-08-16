"""`GemmaClient` — the only concrete `LlmClient` (domain/ports.py) in v1, and
the only module permitted to import the `google-genai` SDK, for the same
reason `QdrantVectorStore`/`Neo4jGraphStore` are the only modules permitted
to import their respective clients (docs/architecture/02-folder-structure.md
§3's gateway pattern, applied here to the LLM instead of the knowledge
stores).

Wraps Gemma via Google AI Studio's Gemini API (CLAUDE.md's AI-stack
decision) using the real async `google-genai` SDK (`client.aio.models.
generate_content`).

**Blank-safe by construction, not by accident**: `MissingApiKeyError` is
raised *eagerly*, at construction, rather than letting a blank key surface
as the SDK's own `APIError` deep inside a live `generate()` call the first
time a node actually invokes it — the same "fail fast with a clear,
project-specific error" instinct `generator/application/registry.py`'s
`UnregisteredSourceError` established back in M12. Genuinely exercised both
ways now: M24 validated the blank-key path against a real blank `.env`; M25
validated the present-key path with real live calls once the user provided
one (`infra/.env`, git-ignored) — including discovering live that this
module's original model-ID guess, `gemma-3-27b-it`, 404s against the real
API (`client.models.list()` is the actual source of truth for what a given
key has enabled; `platform_core/config.py`'s default was corrected to
`gemma-4-26b-a4b-it`, confirmed working).
"""

from __future__ import annotations

import json

from google import genai
from google.genai import types

from soc_platform.agents.domain.ports import LlmResponseError, TokenUsage


class MissingApiKeyError(RuntimeError):
    """Raised at `GemmaClient` construction, not at first use, when
    `GOOGLE_API_KEY` is unset — see module docstring."""


class GemmaClient:
    def __init__(self, api_key: str | None, model: str) -> None:
        if not api_key:
            raise MissingApiKeyError(
                "GOOGLE_API_KEY is not set. Get a key at "
                "https://aistudio.google.com/apikey and add it to infra/.env "
                "(see infra/README.md) before any Layer 6 node that reasons "
                "with Gemma can run."
            )
        self._model = model
        self._client = genai.Client(api_key=api_key)
        # The real token counts from the *most recent* call — a side
        # channel (Module M36's `TokenUsage`, see `agents/domain/ports.py`),
        # not a widened return type. `None` means the SDK's response didn't
        # carry `usage_metadata` at all (observed to happen rarely, not
        # assumed impossible) — callers must treat that as "unknown," never
        # silently coalesce it to zero, since zero would misreport real
        # usage as free.
        self.last_usage: TokenUsage | None = None

    def _record_usage(self, response: types.GenerateContentResponse) -> None:
        metadata = getattr(response, "usage_metadata", None)
        if metadata is None:
            self.last_usage = None
            return
        self.last_usage = TokenUsage(
            prompt_tokens=metadata.prompt_token_count,
            output_tokens=metadata.candidates_token_count,
            total_tokens=metadata.total_token_count,
        )

    async def generate(self, prompt: str, *, system_instruction: str | None = None) -> str:
        config = (
            types.GenerateContentConfig(system_instruction=system_instruction)
            if system_instruction
            else None
        )
        response = await self._client.aio.models.generate_content(
            model=self._model, contents=prompt, config=config
        )
        self._record_usage(response)
        return response.text or ""

    async def generate_json(self, prompt: str, *, system_instruction: str | None = None) -> dict:
        # response_mime_type="application/json" is a real request-mode flag
        # the API honors (confirmed live against Gemma, not assumed from
        # Gemini-model docs) — the model is constrained to emit JSON only,
        # not just asked nicely via prompt text.
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
        )
        response = await self._client.aio.models.generate_content(
            model=self._model, contents=prompt, config=config
        )
        self._record_usage(response)
        text = response.text or ""
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LlmResponseError(
                f"Gemma's JSON-mode response was not valid JSON: {text[:200]!r}"
            ) from exc
        if not isinstance(parsed, dict):
            raise LlmResponseError(
                f"Gemma's JSON-mode response was not a JSON object: {text[:200]!r}"
            )
        return parsed
