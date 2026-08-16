"""The `preliminary_mitre_candidates` deterministic lookup table
(docs/architecture/03-event-schemas.md §5): event signature -> candidate
MITRE technique IDs. Pure function, no I/O — takes only what a
`NormalizedEvent` itself carries (`category`, `class_name`, `activity_name`,
`severity`), the same "cheap, fast, no LLM, no retrieval" design M3 §5
specifies for this layer, deliberately shallower than the MITRE Mapping
Agent's own correlated-evidence reasoning (Module M27).

Every technique ID returned here is one `generator/domain/scenario_catalog.py`
already uses — this table doesn't invent new technique associations, it's the
rule-based mirror of what the synthetic scenarios already encode, so a
malicious event's preliminary candidates and its `_synthetic_ground_truth`
technique agree far more often than not (never guaranteed to match exactly —
that gap is realistic; a real deterministic rule table wouldn't be perfect
either).

`severity` gates the noisier candidates (process/network) so the ~96% of
INFORMATIONAL-severity normal traffic doesn't get a technique candidate
attached to every single event — that would make the field useless as a
"pay attention here" signal. Auth/log/account-change classes don't need the
gate: those OCSF classes are themselves already a strong enough signature
(the mappers only assign `Event Log Activity`, for instance, to actual
log-tampering event types, never routine ones — see M16's mappers).
"""

from __future__ import annotations

from soc_platform.events.domain.normalized_event import Severity

_NOISY_CANDIDATE_MIN_SEVERITY = {
    Severity.MEDIUM,
    Severity.HIGH,
    Severity.CRITICAL,
}


def candidates_for(
    category: str,
    class_name: str,
    activity_name: str,
    severity: Severity,
) -> tuple[str, ...]:
    if class_name == "Authentication":
        if "fail" in activity_name:
            return ("T1110", "T1110.001")
        if severity in _NOISY_CANDIDATE_MIN_SEVERITY:
            return ("T1078",)
        return ()

    if class_name == "Account Change":
        return ("T1136.001", "T1136.003")

    if class_name in {"User Access Management", "Group Management"}:
        return ("T1098", "T1098.001")

    if class_name == "Event Log Activity":
        # Shared OCSF class across AWS/Windows/Linux log-tampering events
        # (M16) — the signature alone can't tell which system, so all three
        # sub-techniques are candidates; the MITRE Mapping Agent (M27), which
        # does know the source, narrows this down.
        return ("T1562.008", "T1070.001", "T1070.002")

    if class_name == "Process Activity" and severity in _NOISY_CANDIDATE_MIN_SEVERITY:
        return ("T1059", "T1059.001")

    if (
        class_name in {"Network Activity", "Tunnel Activity", "DNS Activity"}
        and severity in _NOISY_CANDIDATE_MIN_SEVERITY
    ):
        return ("T1071", "T1071.004", "T1105")

    return ()
