# Frontend

React 19 + TypeScript + Tailwind v4 SOC dashboard skeleton (Module M10). Feature-
sliced layout per `docs/architecture/02-folder-structure.md` §4.

## Layout

- `src/app/` — router, layout shell (nav + live backend-status badge)
- `src/shared/api/` — typed fetch client (`client.ts` — `apiFetch` for
  `/health`, `apiFetchV1` unwrapping the `{data,meta}` envelope for every
  real `/api/v1/*` endpoint since M32) and per-endpoint calls
  (`health.ts`, `incidents.ts`)
- `src/shared/hooks/`, `src/shared/ui/` — cross-feature building blocks
  (`useAlertStream`/`useIncidentTimeline` for data-fetching, `incidentStyles.ts`
  for the status/risk-band styling shared across incident-rendering views)
- `src/entities/` — typed models mirroring backend contracts, populated
  starting M32 (`incident.ts`) — see `src/entities/README.md`
- `src/features/` — one folder per dashboard view, all 4 v1 views real:
  `alert-stream/` (M32), `incident-timeline/` (M33), `mitre-heatmap/`
  (M34), `agent-reasoning/` (M35). `knowledge-search/`, `analytics/`,
  `threat-intel/` are v2-reserved and **not routed**.

## Running it

Via the full stack (recommended — proves the frontend can actually reach the backend):

```sh
cd infra
docker compose up -d
```

Frontend at `http://127.0.0.1:5173` — **use `127.0.0.1`, not `localhost`**, if
anything else on your machine happens to also be listening on 5173; macOS
resolves `localhost` to `::1` first, so an unrelated process bound to the IPv6
loopback can silently shadow Docker's port mapping. (Hit exactly this during
M10's validation — a leftover Vite dev server from a different, unrelated
project was squatting on `[::1]:5173`. Docker itself was never the problem;
`docker exec soc-frontend cat /app/index.html` is the way to check what a
container is actually serving when `curl localhost` looks wrong.)

Standalone, for local development without Docker:

```sh
npm install
npm run dev       # http://localhost:5173, expects backend-api at :8000
npm run test      # vitest
npm run lint       # eslint
npm run typecheck  # tsc -b --noEmit
npm run build      # production build check (not what v1 ships — see below)
```

## Known `npm audit` finding

One high-severity advisory remains on `react-router` (RSC-mode CSRF bypass,
GHSA-qwww-vcr4-c8h2) as of the version installed. This project is a plain
client-rendered Vite SPA — it never uses React Router's RSC/server-actions data
mode, so the advisory doesn't apply to how this code actually runs. Deliberately
**not** downgraded to the version `npm audit fix` suggests: that "fix" reverts
to 7.11.0, which reintroduces over a dozen *other*, previously-patched
React Router CVEs (XSS, open redirect, DoS) that the current version already
fixes. Staying current is the safer choice here, not the riskier one — verified
by re-running `npm audit` against both versions, not assumed.

## v1 vs. dev-server-in-v1

Ships as a Vite dev server container in v1, not a production build behind nginx
(`docs/architecture/01-system-architecture.md` §5) — a static-build/nginx image
is a v2 hardening step, not needed to demonstrate the architecture.
