"""`GemmaClient`'s blank-safe guard, exercised for real against the actual
`google-genai` SDK import — this *is* Module M24's live validation for the
LLM wiring even though `GOOGLE_API_KEY` genuinely isn't set yet (see
`agents/infrastructure/gemma_client.py`'s docstring): a real assertion that
construction fails with a clear, project-specific error, not the SDK's own
opaque one, and that a present (even if fake) key constructs cleanly since
`genai.Client()` itself makes no network call until `generate()` is invoked.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from soc_platform.agents.infrastructure.gemma_client import GemmaClient, MissingApiKeyError


class TestGemmaClientConstruction:
    def test_raises_a_clear_error_when_api_key_is_none(self) -> None:
        with pytest.raises(MissingApiKeyError):
            GemmaClient(api_key=None, model="gemma-3-27b-it")

    def test_raises_a_clear_error_when_api_key_is_blank(self) -> None:
        with pytest.raises(MissingApiKeyError):
            GemmaClient(api_key="", model="gemma-3-27b-it")

    def test_constructs_cleanly_with_a_present_key_no_network_call(self) -> None:
        # google.genai.Client() only opens a lazy HTTP client — constructing
        # it makes no request, so this is safe to run without real network
        # access or a real key's validity.
        client = GemmaClient(api_key="fake-key-for-construction-only", model="gemma-3-27b-it")
        assert client is not None

    def test_last_usage_is_none_before_any_call(self) -> None:
        client = GemmaClient(api_key="fake-key-for-construction-only", model="gemma-3-27b-it")
        assert client.last_usage is None


class TestGemmaClientUsageTracking:
    """Module M36's `last_usage` side channel — exercised against a mocked
    SDK response (no real network call needed, unlike
    `tests/integration/test_parser_agent_gemma_live.py`'s single live
    assertion) since `_record_usage()`'s own logic — reading
    `usage_metadata` off whatever response object it's given — doesn't
    depend on the response being real."""

    def _client_with_mocked_response(self, usage_metadata: object) -> GemmaClient:
        client = GemmaClient(api_key="fake-key-for-construction-only", model="gemma-3-27b-it")
        fake_response = SimpleNamespace(text="hello", usage_metadata=usage_metadata)
        client._client.aio.models.generate_content = AsyncMock(return_value=fake_response)
        return client

    @pytest.mark.asyncio
    async def test_generate_records_real_token_counts(self) -> None:
        usage = SimpleNamespace(
            prompt_token_count=12, candidates_token_count=34, total_token_count=46
        )
        client = self._client_with_mocked_response(usage)

        await client.generate("prompt")

        assert client.last_usage is not None
        assert client.last_usage.prompt_tokens == 12
        assert client.last_usage.output_tokens == 34
        assert client.last_usage.total_tokens == 46

    @pytest.mark.asyncio
    async def test_missing_usage_metadata_is_recorded_as_none_not_zero(self) -> None:
        # A response without `usage_metadata` must never be silently
        # coalesced into "0 tokens used" — that would misreport real usage
        # as free rather than honestly "unknown."
        client = self._client_with_mocked_response(None)

        await client.generate("prompt")

        assert client.last_usage is None
