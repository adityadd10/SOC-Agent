# Data

## `generated/` — synthetic event dataset (Module M15)

103,000 events across all 8 v1 sources, written as JSONL by
`bulk_generate_main.py` (one `<source>.jsonl` file per source, plus
`_manifest.json` recording the seed/mix/per-source counts for reproducing the
exact same dataset later). Git-ignored — this is generated output, not a
fixture to version.

```sh
cd infra
docker compose run --rm --no-deps -v "$(pwd)/../data:/app/data" \
  backend-api python -m soc_platform.interfaces.workers.bulk_generate_main

docker compose run --rm --no-deps -v "$(pwd)/../data:/app/data" \
  backend-api python -m soc_platform.interfaces.workers.validate_dataset_main
```

Last validated run: 103,000 events, distribution 98,870 normal / 2,584
suspicious / 1,546 malicious (~96.0%/2.5%/1.5%, matching the intended
95/2.5/1.5 mix), all 7 catalog scenarios represented, every envelope and
ground-truth record shape-checked — see `backend/src/soc_platform/generator/README.md`
for what's actually in it.

This is the **batch dataset** — separate from the live-Kafka path (M12-M14's
validation already proved `KafkaRawEventPublisher` works); per
`docs/architecture/01-system-architecture.md` §6, the generator produces the
full dataset here, and a curated subset is what actually flows through Kafka
for the live demo pipeline.

## Seed data

### `seed/assets.json`, `seed/users.json` — asset inventory + user directory (Module M18)

21 assets (7 cloud accounts/subscriptions/projects, 4 servers, 10 per-identity
workstations) and 10 users, derived from
`backend/src/soc_platform/generator/infrastructure/fixtures.py`'s identity
pool — not hand-typed independently — so a real generated event's
`actor.user_id`/`actor.username`/`device.hostname`/`actor.account_id`
actually resolves against this directory. **Versioned fixtures**, unlike
`generated/` — committed, regenerated only when `fixtures.py`'s identity
pool changes.

### `seed/mitre_techniques.json` — MITRE ATT&CK reference (Module M19)

16 technique entries (real name/tactics/description, fetched from
attack.mitre.org) — exactly the technique IDs
`backend/src/soc_platform/generator/domain/scenario_catalog.py` uses, no
more. Feeds the `mitre_techniques` Postgres table
(`docs/architecture/04-postgres-schema.md` §3), which backs the
`preliminary_mitre_candidates` UCSO field and the MITRE Heatmap dashboard
(Module M34).

```sh
cd infra
# Regenerate from fixtures.py (only after fixtures.py itself changes):
docker compose run --rm --no-deps -v "$(pwd)/../data:/app/data" \
  backend-api python -m soc_platform.interfaces.workers.generate_seed_data_main

# Load into a running stack's Postgres (safe to re-run — upserts by id):
docker compose run --rm --no-deps -v "$(pwd)/../data:/app/data" \
  backend-api python -m soc_platform.interfaces.workers.load_seed_data_main
```

See `backend/src/soc_platform/context_engine/README.md` for the design
(including why user lookup has two first-class keys — id and username).

### `seed/playbooks.json`, `seed/policies.json` — SOC playbooks + policy (Module M21)

5 real, hand-authored playbooks (brute force, impossible travel, privilege
escalation/credential creation, audit log tampering, process execution/C2)
plus 1 privileged-access policy — written to cover exactly the attack shapes
`generator/domain/scenario_catalog.py` already simulates. Content lives in
`backend/src/soc_platform/knowledge/infrastructure/seed_content.py`; ids are
UUID5s derived from a stable slug, so regenerating doesn't churn ids.

```sh
cd infra
# After loading the seed data above, ingest it into Qdrant (chunk + embed +
# upsert — safe to re-run, upserts by deterministic point id):
docker compose run --rm backend-api python -m soc_platform.interfaces.workers.ingest_knowledge_main
```

See `backend/src/soc_platform/knowledge/README.md` for the ingestion
pipeline design (chunking, embedding, the Qdrant adapter) and live
validation results (including real semantic-search queries against the
ingested content).

## `evaluation/` — evaluation reports (Module M36)

JSON reports from `run_evaluation_main.py` (the "Metrics harness" CLAUDE.md's
v1 scope names) — real precision/recall/F1/suppression rate/latency/cost,
computed by running a stratified, labeled subset of `generated/` through the
real production pipeline (map → build context → compiled LangGraph → Layer 7
validation) and scoring each real prediction against that sample's own real
`_synthetic_ground_truth`. Git-ignored, same as `generated/` — this is
generated output, not a fixture to version.

```sh
cd infra
docker compose run --rm --no-deps -v "$(pwd)/../data:/app/data" \
  backend-api python -m soc_platform.interfaces.workers.run_evaluation_main \
  --per-class 8
```

See `backend/src/soc_platform/evaluation/README.md` for the design (why
this doesn't persist synthetic incidents into Postgres, why `total_cost_usd`
is a real `$0.00` rather than an invented rate, why there's no
`GET /api/v1/analytics/metrics` endpoint yet) and live validation results.

Last validated run (`--per-class 8`, seed 7, 24 samples/120 real Gemma
calls, 0 errors): precision 90.9%, recall 62.5%, F1 74.1%, suppression
rate 54.2%, avg latency 108.5s/event, 145,628 real tokens, $0.00 real
cost. `data/evaluation/latest_run.json` (git-ignored) holds the full
per-sample breakdown.

### Historical incidents — not yet populated

Module M20 explicitly left `related_incident_ids`/`related_alert_ids` empty
rather than build ahead of the `incidents` table's first writer (Module
M24's agents) — see `context_engine/README.md`. Threat intel and GeoIP
(Module M19) are **not** seed data — they're mocked *services*
(`backend/src/soc_platform/context_engine/infrastructure/
{threat_intel_mock,geoip_mock}.py`) computed from `fixtures.py` directly,
nothing to load into Postgres.
