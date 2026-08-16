# Infra

Docker Compose stack for the SOC Intelligence Platform.

## What's here

Five stateful infra services (M8) + a one-shot Kafka topic-init job, plus the
application containers built so far (M9, M10):

| Service | Role | Design doc |
|---|---|---|
| `postgres` | System of record | `docs/architecture/04-postgres-schema.md` |
| `redis` | Cache + live-update pub/sub | `docs/architecture/07-kafka-api-contract.md` §2 |
| `kafka` (+ `kafka-init`) | Event streaming, KRaft mode | `docs/architecture/07-kafka-api-contract.md` §1 |
| `qdrant` | Vector search | `docs/architecture/06-qdrant-design.md` |
| `neo4j` | Knowledge graph | `docs/architecture/05-neo4j-schema.md` |
| `backend-api` | FastAPI app (Context Engine, Memory Manager, Orchestrator, Validation all live inside this one container per the modular-monolith decision) | `docs/architecture/02-folder-structure.md` §1, `backend/README.md` |
| `frontend` | React dashboard, Vite dev server | `frontend/README.md` |

`normalization-worker` and `generator` are still to come (M12–M17).

## Running it

```sh
cd infra
docker compose up -d
docker compose ps          # all services should report healthy
```

- Postgres: `localhost:5432` (`soc_admin` / `soc_dev_password` / db `soc_platform` by default)
- Redis: `localhost:6379`
- Kafka: `localhost:9092` — topics are created automatically by `kafka-init` on first
  boot; verify with `docker compose logs kafka-init`
- Qdrant: HTTP `localhost:6333`, gRPC `localhost:6334`, dashboard at
  `http://localhost:6333/dashboard`
- Neo4j: browser at `http://localhost:7474`, bolt at `localhost:7687`
  (`neo4j` / `soc_dev_password` by default)
- Backend API: `http://localhost:8000` — `/health` does a real Postgres
  connectivity check, `/metrics` is a stub (dashboards are v2)
- Frontend: `http://127.0.0.1:5173` — **use `127.0.0.1`, not `localhost`**; see
  `frontend/README.md`'s port-collision note if `curl localhost:5173` ever looks
  wrong

```sh
docker compose down        # stop, keep data
docker compose down -v     # stop and wipe all volumes — full reset
```

## Environment setup (Module M11)

```sh
cd infra
cp .env.example .env
```

`docker-compose.yml`'s `${VAR:-default}` placeholders already work with zero
setup — every value in `.env.example` matches the inline default, so an
untouched `.env` changes nothing. The one field with no safe default is
`GOOGLE_API_KEY`.

**Getting a Gemma key:** the platform's LLM (`CLAUDE.md`) is Gemma, accessed
through Google AI Studio's Gemini API — that's the hosted endpoint that serves
Gemma models, not a separate "Gemma API."

1. Go to <https://aistudio.google.com/apikey> and create a key (free tier available).
2. Put it in `infra/.env`: `GOOGLE_API_KEY=your-key-here`.
3. `GEMMA_MODEL` in the same file picks which Gemma variant gets called
   (default `gemma-3-27b-it`) — change it if you want a different size.

**Not required yet.** Nothing in the codebase reads `GOOGLE_API_KEY` until the
Agents module (M24) — the full stack boots and every service through M11 is
healthy with it left blank, as confirmed above. Add it whenever it's convenient
before M24, not right now.

## Credentials

All defaults are dev-only placeholders — meant to make `docker compose up` work
immediately after cloning, not to be secure. Never reuse them outside local
development. `infra/.env` is git-ignored (`infra/.env.example` is the
version-controlled template); confirmed with `git check-ignore -v .env`.
