# Validation (Layer 7)

Module M31. Sits between agent output and any action reaching the SIEM or
an analyst's approval queue (docs/architecture/01-system-architecture.md's
Layer 7 section). **All four checks are rule/structural, not another LLM
call asked to "double check"** — the architecture doc is explicit that
"never trust the LLM alone" applies to validation too, not just the
original Decision.

## What's here

- `domain/policy.py` — the structural constants the checks enforce:
  `SUPPRESS_FORBIDDEN_ASSET_TIERS` (Layer 7's own worked example: "never
  auto-suppress anything touching a Tier-0 asset"), `MIN_CONFIDENCE_BY_
  ACTION`. Declared as real Python constants now, loadable from an
  editable policy config file later — the same "mechanism real now, data
  source upgradeable later" pattern M19's mock TI/GeoIP services used.
- `application/checkers.py` — `check_policy`, `check_confidence`,
  `check_permission`, `check_grounding` (the architecture doc's
  "Hallucination Checker", renamed for what it actually verifies — see
  below). Each is a pure function: `AgentState`-shaped inputs in,
  `(passed: bool, detail: str)` out.
- `application/validate.py` — `ValidateAgentOutputUseCase`, which runs all
  four and assembles the result into `incidents.domain.Validation` (M4 §3's
  `validations` table shape). No I/O — `incidents/application/
  persist_agent_run.py` is the composition root that actually persists it.

## The four checks

1. **Policy** — is a `suppress` recommendation ever made against a
   Tier-0 asset? That's the one concrete rule Layer 7 names in the
   architecture doc, implemented exactly.
2. **Confidence** — is Decision's confidence above the threshold required
   for its recommended action class? `escalate` has no floor (routing to a
   human is always safe); `suppress`/`auto_remediate_candidate` do.
3. **Permission** — is this action within what the platform may recommend
   autonomously? v1 has no per-analyst permission model yet, so the
   concrete rule this enforces is asset identification: `auto_remediate_
   candidate` against an unidentified asset (`ucso.asset is None`) fails.
4. **Grounding** (the architecture doc's "Hallucination Checker") — does
   every MITRE technique id and cited playbook trace back to real
   retrieved/preliminary evidence in `AgentState`? Deliberately checks
   *structural* facts only (technique ids, playbook citations,
   Decision/Report agreement) — verifying the LLM-written narrative prose
   itself against structured facts would need another LLM call, which the
   "not another LLM call" rule above rules out.

Three of the four are a **second, independent check on guarantees M27
(MITRE Mapping's hallucination-pool check) and M29 (Decision's citation
requirement) already enforce structurally inside their own node logic** —
deliberately redundant, the same "verify the lock is actually closed
instead of trusting it clicked" defense-in-depth instinct behind checking
anything a prior step already claimed to guarantee.

## M31 validated

See `incidents/README.md` for the full validated-live writeup — this
module's own checks are exercised as part of every `PersistAgentRunUseCase`
run, live-tested there rather than in isolation, since their entire
purpose is to run against a real completed `AgentState`.
