# Enterprise Agentic AI SOC Intelligence Platform

An AI platform that sits between cloud infrastructure and a SIEM: ingesting raw
security events, normalizing them to OCSF, enriching them with security context,
orchestrating multiple LangGraph agents to investigate incidents, retrieving
organizational knowledge via RAG, calculating explainable risk scores, generating
investigation reports, and forwarding only meaningful incidents to the SIEM.

This is not a chatbot and not an LLM wrapper — it's a multi-layer SOC platform with
agents that never touch the knowledge stores directly, whose every recommendation
combines threat intelligence, historical incidents, MITRE mapping, business
criticality, rule logic, and LLM reasoning, and whose every decision is auditable.

## Status

This project is being built module-by-module. See [STATE.md](STATE.md) for current
progress and [CLAUDE.md](CLAUDE.md) for the operating rules and non-negotiable
architecture principles that guide every module.

Architecture documentation lands in `docs/architecture/` starting Module M1.

## Layout

- `docs/architecture/` — system design docs (schemas, topic maps, API contracts)
- `backend/` — FastAPI application (Clean Architecture: domain/application/infra/interfaces)
- `frontend/` — React + TypeScript + Tailwind SOC dashboard
- `infra/` — Docker Compose and infrastructure config
- `data/` — synthetic event datasets and seed data
