"""`UsageTrackingLlmClient` — wraps a real `GemmaClient`, satisfying both
`agents.domain.ports.LlmClient` (so it can be passed straight into
`compile_graph()` in place of a plain `GemmaClient`, transparent to every
node) and `evaluation.domain.ports.UsageTracker` (so `RunEvaluationUseCase`
can read real accumulated token usage back out after each event's graph
run). The only module in `evaluation/` that imports a concrete
`agents.infrastructure` class directly — infrastructure-to-infrastructure
composition across bounded contexts, the same pattern
`incidents/infrastructure/models.py` already established for
`context_engine.infrastructure.models` (M31).
"""

from __future__ import annotations

from soc_platform.agents.infrastructure.gemma_client import GemmaClient
from soc_platform.evaluation.domain.ports import UsageTotals


class UsageTrackingLlmClient:
    def __init__(self, client: GemmaClient) -> None:
        self._client = client
        self._prompt_tokens = 0
        self._output_tokens = 0
        self._total_tokens = 0
        self._unavailable = False

    def reset(self) -> None:
        self._prompt_tokens = 0
        self._output_tokens = 0
        self._total_tokens = 0
        self._unavailable = False

    def totals(self) -> UsageTotals:
        return UsageTotals(
            prompt_tokens=self._prompt_tokens,
            output_tokens=self._output_tokens,
            total_tokens=self._total_tokens,
            unavailable=self._unavailable,
        )

    def _accumulate(self) -> None:
        usage = self._client.last_usage
        if usage is None or usage.total_tokens is None:
            self._unavailable = True
            return
        self._prompt_tokens += usage.prompt_tokens or 0
        self._output_tokens += usage.output_tokens or 0
        self._total_tokens += usage.total_tokens

    async def generate(self, prompt: str, *, system_instruction: str | None = None) -> str:
        result = await self._client.generate(prompt, system_instruction=system_instruction)
        self._accumulate()
        return result

    async def generate_json(self, prompt: str, *, system_instruction: str | None = None) -> dict:
        result = await self._client.generate_json(prompt, system_instruction=system_instruction)
        self._accumulate()
        return result
