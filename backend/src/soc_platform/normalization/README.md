# Normalization (Layer 3)

OCSF mappers built in Module M16 (pure, Kafka-free mapping logic). Dedup
enforcement, validation routing, and the live Kafka consumer pipeline —
`raw.*` → `normalized.events` / `normalization.dlq` — were added in Module
M17, which is also where `events/infrastructure/` (Postgres persistence for
`raw_events`/`normalized_events`) and `interfaces/workers/normalization_main.py`
(the live worker) live.

## What's here

- `domain/` — `SourceMapper`, `NormalizedEventPublisher`, `DlqPublisher`
  ports; `compute_dedup_key()` (the sha256 formula from
  `docs/architecture/03-event-schemas.md` §2), `is_timestamp_valid()` and the
  `Unmapped` bucket constants (§6).
- `application/registry.py` — `MapperRegistry`. Deliberately has **no**
  wiring function baked in (unlike the generator module's
  `build_registry`) — assembling one with all 8 real mappers is the
  composition root's job, done in
  `interfaces/workers/normalization_main.py::build_registry()` (M17), not
  here, per the dependency-direction rule.
- `application/pipeline.py` — `NormalizationPipeline` (M17): the actual use
  case (persist raw → map → validate → dedup → persist+publish normalized,
  or DLQ), built entirely against ports so it's unit-testable with fakes
  (`tests/normalization/fakes.py`) — no live Kafka/Postgres needed to prove
  its branching logic correct.
- `infrastructure/ocsf_classes.py` — real `category_uid`/`class_uid` pairs
  fetched from `schema.ocsf.io` (v1.5.0) during M16, not invented — closing
  the deferral `docs/architecture/03-event-schemas.md` §3 explicitly left
  open for M16.
- `infrastructure/{source}_mapper.py` — one per source, all 8 real (M16).
- `infrastructure/normalized_event_publisher.py`, `dlq_publisher.py` (M17) —
  the only concrete `NormalizedEventPublisher`/`DlqPublisher`, both real
  `aiokafka` producers.

## Live pipeline (M17)

`interfaces/workers/normalization_main.py` is the composition root and the
long-lived consumer: subscribes to all 8 `raw.*` topics under the
`normalization-group` consumer group
(`docs/architecture/07-kafka-api-contract.md` §1), and for every message —

1. Persists the raw event to Postgres `raw_events` (M4 §3's "never requires
   replaying Kafka" promise — happens regardless of what follows).
2. Maps it via the registered `SourceMapper`. A mapper exception → DLQ.
3. Validates the mapped event's timestamp (`is_timestamp_valid`). Invalid → DLQ.
4. Persists to `normalized_events` — `dedup_key` has a unique index (M4 §3),
   so `INSERT ... ON CONFLICT DO NOTHING`; a collision is counted as
   `deduped`, not an error.
5. On a genuine new row, publishes to `normalized.events`, keyed by
   `actor.user_id`/`device.hostname` per the Kafka contract's per-entity
   ordering rule.

Runs as the `normalization-worker` service in `infra/docker-compose.yml`
(same backend image, `command:` overridden — M2's "one image, multiple
entrypoints"), `restart: unless-stopped`. `--max-messages N` exists for
bounded validation/test runs; omitted, it runs forever like the real service.

## Design principle: rule-based severity, never ground-truth-based

Every mapper assigns `severity` from the **raw payload's own fields only** —
never from `_synthetic_ground_truth`, which these mappers have no access to
reason over even if they wanted to (M3 §4's access rule). Disabling audit
logging is always `HIGH` severity by rule, regardless of who did it or
whether the generator happened to label that event malicious. This is "never
trust the LLM alone" (`CLAUDE.md`) starting one layer before any LLM exists —
`tests/normalization/test_mappers.py::test_never_reads_ground_truth_to_decide_mapping`
proves this by mapping the same event with and without ground truth attached
and asserting identical output.

## Validated

- 190 backend tests pass (M16), including a parametrized contract test class
  run against all 8 generator→mapper pairs, and targeted rule-behavior
  checks (AWS `StopLogging`/Windows `1102` always `HIGH`; a Windows logon
  event's actor is the person logging in, `TargetUserName`, not the machine
  account performing the audit, `SubjectUserName`).
- Ran all 8 mappers against the **real M15 dataset** (103,000 events) — zero
  errors, sensible class distribution across every source.
- **M17**: 201 backend tests pass (11 new — pure `NormalizationPipeline`
  unit tests with fakes, plus live integration tests against real
  Postgres+Kafka), ruff clean, import-linter `KEPT` (97 files/342 deps). Ran
  the real Alembic migration against live Postgres (`raw_events`,
  `normalized_events`, exactly M4 §3's shape, `timestamptz` columns —
  caught and fixed a real bug where the ORM's bare `Mapped[datetime]`
  defaulted to timezone-*naive* `TIMESTAMP` before the migration was ever
  applied). Ran the real `normalization-worker` against the actual leftover
  `raw.*` Kafka data from Modules M12–M14's own live-Kafka validation runs
  (never previously consumed by anything) — all 8 sources present, 806
  events successfully normalized into Postgres with a sensible OCSF
  category/class/severity distribution, and the DLQ correctly caught the
  small number of intentionally-minimal test fixtures that M12's own Kafka
  round-trip test (and this module's own DLQ integration test) had left on
  `raw.aws_cloudtrail`/`raw.dns` — proof the DLQ path works, not a pipeline
  bug. Also caught and fixed a genuine test-design bug while building the
  live integration tests: a fixed-content test event's `dedup_key` is
  content-derived and therefore stable *across separate test runs*, not
  just within one — the first version of the dedup test would spuriously
  fail on any second run of the suite; fixed by folding a per-run marker
  into the entity-determining field, then verified by literally running the
  suite twice in a row. Separately caught and fixed a cross-test Postgres
  connection failure (`asyncpg` connections are bound to the event loop
  that created them; pytest-asyncio's default per-test-function event loop
  broke the shared connection pool across test functions) via an autouse
  `tests/integration/conftest.py` fixture that disposes the pool before
  each DB-touching test.

## A correction made along the way

`RawEvent`/`SourceType` were originally built inside `generator/domain/` in
Module M12 — a deviation from `docs/architecture/02-folder-structure.md`'s
plan, which puts general Layer 1/2 event contracts in their own `events/`
module. Fixed in this module (M16), before `NormalizedEvent` could be added
in the wrong place too: `RawEvent`, `SourceType`, `GroundTruth`, and
`BehaviorClass` moved to `events/domain/`; `BehaviorMix` (genuinely
generator-specific sampling logic) stayed in `generator/domain/`. ~30 files
touched, entirely mechanical import-path changes — caught before 20 more
modules could build on the wrong location.
