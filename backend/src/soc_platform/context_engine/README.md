# Context Engine (Layer 4)

Module M18 built the asset inventory + user directory (`AssetContext`/
`ActorContext`). Module M19 added threat intel, GeoIP, and the MITRE
technique reference (`ThreatIntelContext`, `GeoContext`,
`MitreTechniqueReference`, `preliminary_mitre_candidates`). Module M20 adds
the last UCSO sub-object (`HistoricalContext`) and — the actual point of
this whole layer — `UnifiedSecurityContext` and `BuildContextUseCase`,
which assembles one from a real `NormalizedEvent` by calling every port
M18-M20 defined. Phase 5 (Context Engine) is now complete.

## What's here

- `domain/models.py` — `AssetCriticality`, `Environment`, `IpReputation`
  enums; `AssetContext`, `ActorContext`, `NormalLoginHours`,
  `ThreatIntelContext`, `GeoContext`, `MitreTechniqueReference` —
  framework-free dataclasses matching the UCSO's fields exactly.
- `domain/ports.py` — `AssetRepository`, `UserRepository`,
  `ThreatIntelService`, `GeoIpService`, `MitreTechniqueRepository`. Lookup
  keys deliberately mirror what `NormalizedEvent.actor`/`.device`/
  `.observables` already carry so Module M20 never needs a translation layer.
- `domain/mitre_candidate_rules.py` — `candidates_for()`, the
  `preliminary_mitre_candidates` deterministic lookup: pure function, event
  signature (`category`/`class_name`/`activity_name`/`severity`) in,
  candidate technique IDs out. No I/O, no LLM — M3 §5's "cheap and fast"
  design, deliberately shallower than the MITRE Mapping Agent (M27).
- `domain/geo_math.py` — `haversine_km()`, pure great-circle distance.
- `infrastructure/models.py`, `repository.py` — SQLAlchemy ORM +
  implementations, against the `assets`/`users`/`mitre_techniques` tables
  (`docs/architecture/04-postgres-schema.md` §3).
- `infrastructure/threat_intel_mock.py`, `geoip_mock.py` — the only concrete
  `ThreatIntelService`/`GeoIpService` in v1
  (`docs/architecture/01-system-architecture.md` §6's "mocked feeds in v1"
  decision). Both are built from `generator/infrastructure/fixtures.py`'s
  own known-bad indicators and region coordinates, not a second independent
  dataset — this is also where `firewall_mapper.py`/`dns_mapper.py`'s
  explicitly deferred "no hardcoded known-bad IP/domain list, that's Layer
  4's job" promise gets kept.
- `infrastructure/mitre_techniques_reference.py` — real ATT&CK data for
  exactly the 16 technique IDs `generator/domain/scenario_catalog.py` uses,
  fetched from attack.mitre.org (see its module docstring for which lookups
  succeeded live vs. fell back to established framework knowledge after a
  repeatable fetch failure).
- `infrastructure/seed_loader.py` — idempotent upsert (`ON CONFLICT DO
  UPDATE`) from plain JSON records into those tables.
- `domain/ucso.py` — `UnifiedSecurityContext` (the UCSO itself) and
  `EnrichmentCompleteness`/`ContextMetadata`. `to_dict()` matches M3 §5's
  example JSON exactly — this is what eventually lands in
  `incidents.ucso_snapshot` once Module M24's agents exist.
- `application/build_context.py` — `BuildContextUseCase.build()`: resolves
  asset (`device.hostname` then `actor.account_id`), actor (`user_id` then
  `username` fallback), the primary TI indicator (`actor.source_ip` then the
  first ip/domain observable), geo (only if a source IP exists), the
  preliminary MITRE candidates, and historical context — then reports
  per-field `EnrichmentCompleteness`, all against ports only (testable with
  `tests/context_engine/fakes.py`, no live infra required).
- `infrastructure/historical_repository.py` — the only concrete
  `HistoricalContextRepository`. `similar_event_count_24h` is a real
  Postgres query over `normalized_events` (M17) — genuinely populated data.
  `related_incident_ids`/`related_alert_ids` are hardcoded empty: the
  `incidents` table has no rows until Module M24's agents create the first
  one — an honest, documented gap (see the section below), not a forgotten
  TODO.
- `interfaces/workers/demo_build_context_main.py` — the composition root:
  reads real recent `normalized_events` back, builds a UCSO for each with
  the real repositories + real mock services, and logs a summary — this use
  case has no HTTP endpoint yet (that's Module M32's job), so this is how
  you actually see Phase 5 work end to end right now.

## Why `HistoricalContext`'s incident fields are hardcoded empty, not stubbed

M3 §5 describes `historical_context` as coming from "querying Postgres/Neo4j
via the Memory Manager" — but the Memory Manager doesn't exist until Module
M23, and the `incidents` table has no writer until Module M24's agents run.
Building either now, just so this field could return something, would be
exactly the "design for a future module" `CLAUDE.md`'s continuity protocol
rules out. The Memory Manager gateway rule itself only gates Qdrant/Neo4j
clients (`docs/architecture/01-system-architecture.md` §5) — it says nothing
about Postgres, which is the system of record every other Context Engine
repository (M18's asset/user directory, M19's MITRE reference) already
queries directly. So `similar_event_count_24h` — a real, useful signal
computable from data that already exists — is implemented for real right
now; the two incident-shaped fields wait for the modules that actually
produce incidents, and say so explicitly rather than pretending to be done.

## Seed data is derived from the generator's fixtures, not hand-typed twice

`generator/infrastructure/fixtures.py`'s `IDENTITY_POOL`/`SERVERS`/
`AWS_ACCOUNTS`/`AZURE_SUBSCRIPTIONS`/`GCP_PROJECTS` already **are** this
project's fake organization — M13/M14's own docstrings said as much
("the natural seed for Module M18's real asset/user directory later").
`interfaces/workers/generate_seed_data_main.py` derives
`data/seed/{assets,users}.json` directly from those fixtures instead of
re-typing a second, independent list that could silently drift out of sync.
`tests/context_engine/test_seed_data_generation.py` guards the derivation
itself (every identity has a user + a workstation, every cloud
account/server is represented, IDs are unique); a live integration test
(`tests/integration/test_context_engine_repository_live.py`) proves the
upsert-then-read-back path against real Postgres.

`interfaces/workers/load_seed_data_main.py` loads the committed JSON into a
running stack:

```sh
cd infra
docker compose run --rm --no-deps -v "$(pwd)/../data:/app/data" \
  backend-api python -m soc_platform.interfaces.workers.load_seed_data_main
```

(`generate_seed_data_main.py` is only re-run if `fixtures.py`'s identity
pool ever changes — its output is a versioned fixture, hand-reviewed like
any other generated artifact in this codebase, not regenerated per deploy.)

## Two identity spaces, one directory — by design, not a bug

Windows events carry `actor.user_id` as a SID (`S-1-5-21-...-1004`), not the
AIDA-style IAM id the cloud sources and `users.id` use — an `AssetRepository
.get(user_id=...)`-only lookup would miss every Windows-sourced actor. This
is exactly why `UserRepository` has **two** first-class lookup methods,
`get()` and `get_by_username()`: every source's mapper reliably sets
`actor.username` even when its native `user_id` format differs, so the
username path is the universal fallback. Verified against real M17
normalized-event data, not assumed: every `S-1-5-*` SID's paired
`actor.username` resolves via `get_by_username()` to the same person the
AIDA-style id would have. Module M20's `BuildContextUseCase` is expected to
try `get(user_id)` first, then `get_by_username(username)`.

## Mock feeds only ever answer with what real fixture data backs

`MockThreatIntelService` returns `MALICIOUS` for the exact C2 IPs/suspicious
country IPs/malicious domains `generator/infrastructure/fixtures.py` already
uses to build malicious scenario events, `CLEAN` for its normal-domain list,
and `UNKNOWN` for everything else — deliberately no invented "suspicious"
tier, since there's no real fixture data to back one with (see
`IpReputation`'s docstring). `MockGeoIpService` resolves exactly the IP
shapes the generator produces (home-region-prefixed "normal" IPs,
fixed suspicious-country IPs) against real AWS region/national-capital
coordinates, computing `distance_from_normal_km` via `haversine_km()`
against the *specific actor's* `normal_locations` baseline — the same IP can
be anomalous for one user and routine for another.

## Validated

257 backend tests pass (33 new: domain value-object/rule-table/geo-math
tests, a MITRE-reference-vs-scenario-catalog consistency guard, mock TI/GeoIP
unit tests, and live Postgres integration tests), ruff clean, import-linter
`KEPT` (114 files/392 deps). Ran the real migrations against live Postgres,
generated and loaded the actual seed data (21 assets, 10 users, 16 MITRE
techniques), then cross-checked all three M19 pieces against **real M17
`normalized_events` rows** (not fresh fixtures), not just unit-test fixtures:
- `candidates_for()` over every real normalized event: the ~96% informational
  majority correctly got zero candidates; the rest split sensibly across
  T1098/T1110/T1071/T1136/T1562/T1078/T1059 in proportions matching the
  known scenario mix.
- `MockThreatIntelService.lookup()` over every real observable IP: 25 correct
  `MALICIOUS` hits, zero false `CLEAN`s, the rest honestly `UNKNOWN`.
- `MockGeoIpService.resolve()` over real distinct source IPs: only the
  genuinely suspicious-country IPs came back anomalous against a
  multi-region actor baseline — home-region traffic stayed clean.

(M18's own validation — asset/user directory resolving against real
normalized-event data — carries forward unchanged; see the section above.)

## M20 validated

278 backend tests pass (21 new: `HistoricalContext` value-object tests,
`BuildContextUseCase` unit tests against fakes covering every resolution
path — asset via hostname/account_id, actor via user_id/username fallback,
TI indicator selection, geo presence, completeness flags — and live Postgres
integration tests), ruff clean, import-linter `KEPT` (118 files/425 deps).

Found and fixed a real bug the moment `SqlAlchemyHistoricalContextRepository`
first ran against live Postgres (not caught by any earlier unit test, since
those never touch a real driver): asyncpg raised `AmbiguousParameterError`
on a nullable text parameter compared with `IS NOT NULL` and no other typed
anchor in the query. Fixed by explicit `CAST(:param AS text)` — and a second
attempt using `::text` shorthand instead broke differently (a `PostgresSyntaxError`,
because SQLAlchemy's `text()` parses a literal `::` as an *escaped* colon,
not a Postgres cast operator, so `:param::text` never becomes a bind
parameter at all) — worth documenting since it's a genuine `text()` gotcha,
not a one-off mistake.

Ran `demo_build_context_main.py` against 400 real recent `normalized_events`
rows spanning M12-M20's entire pipeline: 173 assets resolved, 178 actors
resolved, 300 threat-intel lookups attempted, 297 geo resolutions attempted
— all without error. Also ran it against the specific seed-backed event
`tests/integration/test_build_context_live.py` creates (a failed login as
the real seed user `j.alvarez` from a real C2 IP): asset, actor, threat
intel (`malicious`), and `preliminary_mitre_candidates` (`T1110`,
`T1110.001`) all resolved correctly end to end, and `similar_event_count_24h`
correctly grew across repeated runs within the same 24h window — real
historical correlation, not a mocked answer.
