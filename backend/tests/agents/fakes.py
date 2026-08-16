"""Test doubles for the two external dependencies agent nodes take: `FakeLlmClient`
(`agents.domain.ports.LlmClient`, what makes Parser's/MITRE Mapping's
LLM-assisted branches unit-testable without a live Gemma call) and
`FakeMemoryManager` (duck-types `knowledge.application.memory_manager.
MemoryManagerService`'s surface, what makes Correlation's/MITRE Mapping's
Memory Manager calls unit-testable without live Qdrant/Neo4j) — mirroring
`tests/knowledge/fakes.py`'s role for `VectorStore`/`EmbeddingService` one
level up the call chain.
"""

from __future__ import annotations

from soc_platform.agents.domain.ports import LlmResponseError
from soc_platform.knowledge.domain.retrieval_models import (
    BlastRadiusNode,
    CampaignMatch,
    RetrievedDocument,
)


class FakeLlmClient:
    """Configure exactly one of `json_response` / `raise_error` /
    `return_non_dict`. Records every call for assertions on what was sent.
    """

    def __init__(
        self,
        json_response: dict | None = None,
        raise_error: Exception | None = None,
        return_non_dict: bool = False,
    ) -> None:
        self._json_response = json_response
        self._raise_error = raise_error
        self._return_non_dict = return_non_dict
        self.calls: list[tuple[str, str | None]] = []

    async def generate(self, prompt: str, *, system_instruction: str | None = None) -> str:
        self.calls.append((prompt, system_instruction))
        if self._raise_error:
            raise self._raise_error
        return str(self._json_response or "")

    async def generate_json(self, prompt: str, *, system_instruction: str | None = None) -> dict:
        self.calls.append((prompt, system_instruction))
        if self._raise_error:
            raise self._raise_error
        if self._return_non_dict:
            raise LlmResponseError("fake: response was not a JSON object")
        return self._json_response or {}


class FakeMemoryManager:
    """Duck-types just the three methods agent nodes actually call
    (`blast_radius`/`campaign_by_observable`/`retrieve`) — not the full
    `MemoryManagerService` surface, matching this test suite's established
    "fake only what's actually called" convention.
    """

    def __init__(
        self,
        blast_radius_by_asset: dict[str, tuple[BlastRadiusNode, ...]] | None = None,
        campaign_matches_by_observable: dict[tuple[str, str], tuple[CampaignMatch, ...]]
        | None = None,
        retrieve_results: tuple[RetrievedDocument, ...] | None = None,
    ) -> None:
        self._blast_radius = blast_radius_by_asset or {}
        self._campaign_matches = campaign_matches_by_observable or {}
        self._retrieve_results = retrieve_results or ()
        self.blast_radius_calls: list[str] = []
        self.campaign_calls: list[tuple[str, str]] = []
        self.retrieve_calls: list[tuple[str, str, dict | None, int]] = []

    async def blast_radius(self, asset_id: str) -> tuple[BlastRadiusNode, ...]:
        self.blast_radius_calls.append(asset_id)
        return self._blast_radius.get(asset_id, ())

    async def campaign_by_observable(
        self, observable_type: str, value: str
    ) -> tuple[CampaignMatch, ...]:
        self.campaign_calls.append((observable_type, value))
        return self._campaign_matches.get((observable_type, value), ())

    async def retrieve(
        self, query: str, collection: str, filters: dict | None = None, top_k: int = 5
    ) -> tuple[RetrievedDocument, ...]:
        self.retrieve_calls.append((query, collection, filters, top_k))
        return self._retrieve_results
