"""Requires a real `GOOGLE_API_KEY` (Module M25) — belongs in
tests/integration/, not beside `agents`' fake-backed unit tests, per
docs/architecture/02-folder-structure.md §5.

Deliberately **one test, one real Gemma call** — the key is free-tier with
real rate limits (see `agents/README.md`'s "used sparingly" note); this
suite's job is to prove the real wire-up (`GemmaClient` -> JSON mode ->
`parser.run()`) works end to end, not to exhaustively test prompt quality
(that's what `tests/agents/test_nodes.py`'s fake-backed cases already do,
for free, on every run).

Skips itself cleanly (not an error) when no key is configured — the same
"this passes/skips depending on real current state, don't fake it" honesty
as every other conditionally-live test in this suite.

Also asserts `GemmaClient.last_usage` (Module M36's real token-usage
tracking, added for the evaluation harness's "cost" metric) is populated
by this same real call — reusing this test's already-budgeted live call
rather than spending a second one just to prove usage tracking works.
"""

from __future__ import annotations

import pytest
from tests.agents.fixtures import _event, make_ucso

from soc_platform.agents.application.nodes import parser
from soc_platform.agents.domain.agent_state import initial_state
from soc_platform.agents.infrastructure.gemma_client import GemmaClient, MissingApiKeyError
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_parser_node_extracts_a_real_narrative_via_live_gemma() -> None:
    settings = get_settings()
    try:
        llm = GemmaClient(api_key=settings.google_api_key, model=settings.gemma_model)
    except MissingApiKeyError:
        pytest.skip("GOOGLE_API_KEY not set — see infra/README.md")

    # Give the model something concrete to find beyond the UCSO's own
    # structural fields, so a genuinely-empty response wouldn't pass by luck.
    event = _event(
        message=(
            "Failed RDP login for user j.alvarez from host WIN-DESKTOP-07, "
            "3 consecutive attempts."
        )
    )
    state = initial_state(make_ucso(event=event))

    result = await parser.run(state, llm=llm)

    parsed = result["parsed"]
    assert parsed.narrative is not None
    assert len(parsed.narrative) > 0
    assert result["evidence_log"][0].confidence.value == 0.7

    assert llm.last_usage is not None
    assert llm.last_usage.total_tokens is not None
    assert llm.last_usage.total_tokens > 0
