# Evaluation (Module M36)

Start of Phase 9. CLAUDE.md's v1 scope line, implemented literally:
"Evaluation harness runs against a labeled subset, not the full 100k."
The one bounded context permitted to read `RawEvent.ground_truth`
(`events/domain/ground_truth.py` names this module by number) — scoring
predictions against known-correct labels is the entire point of an
evaluation harness; every other module treats ground truth as something
that does not exist.

## What's here

- `domain/models.py` — `SampleResult` (one labeled event, run once,
  scored against its own ground truth) and `EvaluationSummary` (the six
  CLAUDE.md metrics — precision, recall, F1, suppression rate, latency,
  cost — plus the confusion-matrix counts they're computed from, shown
  rather than hidden).
- `domain/sampling.py` — `select_stratified_subset()`: pure, seeded,
  draws up to N events from each of `normal`/`suspicious`/`malicious`
  deterministically. Honestly returns fewer than requested if a class
  doesn't have enough candidates, rather than silently misrepresenting
  the subset's real composition.
- `domain/metrics.py` — `compute_summary()`: pure aggregation, a list of
  `SampleResult` in, one `EvaluationSummary` out. Split out from
  `application/` specifically so the six metrics are unit-testable
  against hand-constructed samples with an exactly known-correct answer.
- `domain/ports.py` — `UsageTracker` (real Gemma token usage, read after
  each event's graph run).
- `application/run_evaluation.py` — `RunEvaluationUseCase`: runs each
  sample through the *real* production pipeline (map → build context →
  compiled LangGraph → Layer 7 validation), never a parallel
  reimplementation, so a passing evaluation run is evidence about the
  real pipeline, not a copy of it that could silently drift.
- `infrastructure/dataset_loader.py` — reads the real M15
  `data/generated/*.jsonl` dataset back into `RawEvent` objects via
  `RawEvent.from_envelope_dict()`, the exact inverse of what
  `FileRawEventPublisher` (M15) wrote.
- `infrastructure/usage_tracking_llm_client.py` — `UsageTrackingLlmClient`
  wraps a real `GemmaClient`, satisfying both `agents.domain.ports.
  LlmClient` (drop-in for `compile_graph()`) and this module's own
  `UsageTracker` port, accumulating real token counts across however many
  calls one event's graph run makes.

## Real token usage, added to `GemmaClient` itself (not just this module)

`agents/infrastructure/gemma_client.py::GemmaClient.last_usage` is a new
side channel — the real `usage_metadata` (`prompt_token_count`/
`candidates_token_count`/`total_token_count`) off the actual
`google-genai` SDK response, read after every `generate()`/
`generate_json()` call. Not a widened `LlmClient` Protocol: every node
still just calls `generate()`/`generate_json()` exactly as before,
unaware usage tracking exists. `None` (not `0`) when the SDK doesn't
report `usage_metadata` for a given call — a real "unknown," never
silently coalesced into "0 tokens used."

**Cost is a real `$0.00`, not an invented placeholder rate.** Gemma
models served through Google AI Studio's Gemini API have no paid tier at
all for this model family (confirmed live in M25 — `client.models.list()`
showed only free-tier-rate-limited models on this key — and via Google's
own published pricing, which lists no per-token rate for Gemma). So
`EvaluationSummary.total_cost_usd` is a genuine fact about this
deployment today, not a hypothetical "what this would cost at some rate
this project chose not to compute." Real token totals are still tracked
and reported — the meaningful resource metric until/unless a paid model
is ever configured.

## Deliberately does not persist to Postgres

No `incidents`/`agent_runs`/`agent_run_steps` row is written for any
evaluation sample. This is a scoring run over synthetic data, not real
production traffic — writing 24+ synthetic "incidents" into the same
tables the dashboard (M32-M35) renders would pollute what an analyst sees
there with rows no analyst asked for. The evaluation report (JSON,
`interfaces/workers/run_evaluation_main.py --output`) is this module's
own durable record instead.

## Scope: no `GET /api/v1/analytics/metrics` in this module

`docs/architecture/07-kafka-api-contract.md` §4 lists this endpoint as
v1, tied to "M36 evaluation results." STATE.md's M36 row names this
module "Metrics harness" only, and `docs/architecture/02-folder-
structure.md`'s frontend layout keeps `analytics/` v2-reserved and
**unrouted** — no dashboard view exists to call this endpoint in v1. Built
here would mean either a new Postgres table M4 §3 never designed (this
schema doc's own 15-table list has no `evaluation_runs` row) or serving
stale data from a JSON file through a live HTTP surface with no consumer
— matching the same "don't build ahead of what's needed" call M20 made
for `HistoricalContext`'s incident fields and M22 made for `Incident`
graph nodes: a real, deliberate deferral, documented here rather than
silently skipped.

## Running it

```sh
cd infra
docker compose run --rm --no-deps -v "$(pwd)/../data:/app/data" \
  backend-api python -m soc_platform.interfaces.workers.run_evaluation_main \
  --per-class 8
```

Writes a JSON report to `data/evaluation/latest_run.json` by default
(`--output` to change it) and prints the same summary to stdout.

## M36 validated live — a real run, not a projection

462 backend tests pass in total (31 new: 20 in `tests/evaluation/` —
sampling determinism/honesty, all six metrics' exact arithmetic against
hand-constructed samples with a known-correct answer,
`RunEvaluationUseCase`'s status derivation and per-sample error
isolation; 3 new `GemmaClient` usage-tracking unit tests; 3 live
integration tests, no Gemma calls, proving the dataset loader reads the
real 103k-row M15 dataset and a real mapper correctly maps a real loaded
row; 1 assertion added to the existing live Parser/Gemma test proving
`last_usage` is populated by a real call rather than spending a second
one just to prove it), ruff clean, import-linter `KEPT` (206 files/848
deps — one new bounded context, both layers registered in the
knowledge-gateway contract).

Then the harness itself: one real run, `--per-class 8` (24 samples, 8 per
behavior class, seed 7), every event through the real 9-node pipeline —
120 real Gemma calls, zero errors, zero calls with unreported usage:

| Metric | Value |
|---|---|
| Precision | 90.9% |
| Recall | 62.5% |
| F1 | 74.1% |
| Suppression rate | 54.2% |
| Avg latency | 108.5s/event |
| p95 latency | 170.5s/event |
| Total tokens | 145,628 |
| Total cost | $0.00 (real — see above) |

Confusion matrix: TP=10, FP=1, TN=7, FN=6 (24 samples: 8 normal, 8
suspicious, 8 malicious) — precision/recall/F1 hand-verified against
these exact counts (10/11 = 0.9091, 10/16 = 0.625, harmonic mean =
0.7407), matching the report to the decimal.

**Read honestly, not spun**: 62.5% recall means the platform missed 6 of
16 real non-normal events (suppressed them) in this one 24-sample run —
a real number worth knowing, not hidden behind an aggregate F1. All 6
misses were `suspicious`, not `malicious` (every one of the 8 real
malicious samples was correctly not-suppressed) — a genuinely useful
signal a labeled-subset harness exists to surface, not something a
6-metric summary alone would have shown; visible here because
`by_behavior_class` and the per-sample report both survive into the
JSON output rather than being averaged away.

One real fallback path fired live during this run, not just in a unit
test: Risk Assessment's Gemma call returned a JSON array instead of an
object for one malicious sample (`risk_assessment.py`'s documented
`LlmResponseError` path) — logged as a warning, degraded to rule-only
scoring, and the run continued without that sample erroring out,
confirming M28's fallback design holds under real, unscripted API
variance.

