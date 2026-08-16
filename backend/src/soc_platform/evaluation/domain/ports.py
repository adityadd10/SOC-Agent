"""`UsageTracker` — the port `RunEvaluationUseCase` reads real Gemma
token usage through, kept out of `application/` per the standard
dependency-direction rule (business logic never imports concrete
infrastructure directly). The one implementation
(`evaluation/infrastructure/usage_tracking_llm_client.py::
UsageTrackingLlmClient`) wraps a real `GemmaClient` and also implements
`agents.domain.ports.LlmClient` — it's passed into `compile_graph()` in
place of a plain `GemmaClient` so every node's calls flow through it
transparently, then read back out here after each event's graph run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class UsageTotals:
    prompt_tokens: int
    output_tokens: int
    total_tokens: int
    unavailable: bool


class UsageTracker(Protocol):
    def reset(self) -> None:
        """Clears accumulated totals — called before each event's graph
        run so `totals()` reflects that one run's calls only, not a
        running total across the whole evaluation batch."""
        ...

    def totals(self) -> UsageTotals:
        """Accumulated usage across every `generate()`/`generate_json()`
        call since the last `reset()`."""
        ...
