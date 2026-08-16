# CLAUDE.md — Project Instructions for Claude Code Sessions

This file is auto-loaded at the start of every Claude Code session in this repo.
Read it, then read `STATE.md`, before doing anything else.

## Project

**Enterprise Agentic AI SOC Intelligence Platform** — an AI platform sitting between
cloud infrastructure and a SIEM. Ingests raw security events, normalizes them (OCSF),
enriches them with security context, orchestrates multiple LangGraph agents to
investigate incidents, retrieves organizational knowledge via RAG, calculates
explainable risk scores, generates investigation reports, and forwards only
meaningful incidents to the SIEM. Not a chatbot, not an LLM wrapper.

Full architectural brief and rationale live in `docs/architecture/` (populated
starting Module M1). This file only holds the operating rules a session needs
before reading anything else.

## Continuity protocol (read this first, every session)

This project is built in small, self-contained **modules** (see `STATE.md` for the
full list and current status) because development happens under a Claude Pro plan's
usage limits — a module must be small enough to finish inside one sitting.

1. **At session start:** read `STATE.md`. Find the first module marked `not started`
   or `in-progress`. That is the only module to work on this session.
2. **Do not jump ahead.** Do not write code or design for a future module even if it
   seems convenient right now. Future modules may change earlier decisions once we
   actually reach them.
3. **At session end (module complete):** update `STATE.md` — mark the module `done`,
   write a one-line note on what it produced, advance the "Next module" pointer,
   append a line to the session log.
4. **If a module runs long and budget looks tight:** stop at the nearest clean
   sub-point (a file fully written, not half-edited), mark it `in-progress` in
   `STATE.md` with a note on exactly what remains, and stop. Do not push through and
   risk leaving broken intermediate state.
5. **Prefer many small file writes over one giant dump.** It's cheaper to resume from
   and cheaper to review.

## Non-negotiable architecture principles

These hold across every module, regardless of which agent/service is being built:

- **Agents never access Qdrant or Neo4j directly.** All memory/knowledge access goes
  through the Memory Manager service. No exceptions, no "just this once."
- **Never trust the LLM alone.** Every risk/decision output must combine threat
  intelligence + historical incidents + MITRE mapping + business criticality + rules
  + LLM reasoning — not LLM reasoning alone.
- **Every AI decision must carry:** confidence, evidence, reason, supporting alerts,
  retrieved documents, risk score, recommended action. If any of these is missing,
  the output is incomplete, not "good enough."
- **Every suppressed alert is still logged.** Suppression is a decision, not a
  deletion.
- **Every analyst override feeds back into knowledge** (Qdrant/Neo4j/Postgres, via
  the Memory Manager) so future investigations improve.
- **Every AI recommendation is auditable** — traceable inputs, retrieved docs, and
  reasoning steps, not just a final answer.

## Engineering conventions

- Clean Architecture: domain / application / infrastructure / interfaces separation.
  Business logic never imports infrastructure directly — through repository/service
  interfaces (dependency injection).
- Everything async (FastAPI + async SQLAlchemy).
- SOLID. Every module independently testable.
- Backend: FastAPI, Python, async SQLAlchemy, PostgreSQL.
- Streaming: Kafka, Redis.
- AI: LangGraph + LangChain, **Gemma only for v1**, accessed via Google AI
  Studio's Gemini API (`google-genai` SDK, `GOOGLE_API_KEY`) since that's the
  hosted endpoint that serves Gemma models — provider-abstracted so a different
  provider can be added later without touching agent logic.
- Vector DB: Qdrant. Knowledge graph: Neo4j.
- Frontend: React, TypeScript, Tailwind, React Flow, Cytoscape.js.
- Containerization: Docker / Docker Compose.
- Assume this project eventually goes open source — write it at that quality bar.
  Prefer maintainability over shortcuts.

## v1 scope (current build — see STATE.md for the authoritative module list)

- 6 fully working LangGraph agents: Parser, Correlation, MITRE Mapping,
  Risk Assessment, Decision, **Report**.
- 3 stubbed agents with defined interfaces (built out in v2): Threat Intelligence,
  Investigation, Explanation.
- 4 dashboard views: Alert Stream, Incident Timeline, MITRE Heatmap, Agent Reasoning
  trace (+ approve/override action).
- Synthetic generator produces 100k+ events; live demo path processes a curated
  subset end-to-end.
- Evaluation harness runs against a labeled subset, not the full 100k.

Do not silently expand scope beyond this without the module list in `STATE.md`
being updated first.

## Git

- Do not commit or push unless explicitly asked. Work in the working tree; the user
  will direct commits.
