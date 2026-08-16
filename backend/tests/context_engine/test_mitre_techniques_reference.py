"""Guards MITRE_TECHNIQUES against drifting from what the generator's own
scenario catalog actually uses — the same "only what this project's data
needs, and it must actually match" discipline as
tests/context_engine/test_seed_data_generation.py for assets/users.
"""

from __future__ import annotations

from soc_platform.context_engine.infrastructure.mitre_techniques_reference import (
    MITRE_TECHNIQUES,
)
from soc_platform.generator.domain.scenario_catalog import (
    BRUTE_FORCE_AUTHENTICATION,
    C2_COMMUNICATION,
    IMPOSSIBLE_TRAVEL_LOGIN,
    LOGGING_DISABLED,
    NEW_CREDENTIAL_CREATION,
    PRIVILEGE_ESCALATION_VIA_POLICY,
    SUSPICIOUS_PROCESS_EXECUTION,
)

_ALL_SCENARIOS = (
    IMPOSSIBLE_TRAVEL_LOGIN,
    LOGGING_DISABLED,
    PRIVILEGE_ESCALATION_VIA_POLICY,
    NEW_CREDENTIAL_CREATION,
    BRUTE_FORCE_AUTHENTICATION,
    SUSPICIOUS_PROCESS_EXECUTION,
    C2_COMMUNICATION,
)


class TestMitreTechniquesReference:
    def test_covers_exactly_every_technique_id_the_scenario_catalog_uses(self) -> None:
        scenario_ids = {t.id for scenario in _ALL_SCENARIOS for t in scenario.technique_ids}
        reference_ids = {t.technique_id for t in MITRE_TECHNIQUES}
        assert reference_ids == scenario_ids

    def test_no_duplicate_technique_ids(self) -> None:
        ids = [t.technique_id for t in MITRE_TECHNIQUES]
        assert len(ids) == len(set(ids))

    def test_every_entry_has_a_name_tactics_and_description(self) -> None:
        for technique in MITRE_TECHNIQUES:
            assert technique.name.strip()
            assert len(technique.tactics) >= 1
            assert technique.description.strip()

    def test_tactics_are_real_attck_tactic_names_not_hallucinated(self) -> None:
        # The exact, closed set of ATT&CK Enterprise tactic names — guards
        # against a repeat of the "Stealth" hallucination one live fetch
        # produced during this module (see mitre_techniques_reference.py's
        # module docstring).
        valid_tactics = {
            "Reconnaissance",
            "Resource Development",
            "Initial Access",
            "Execution",
            "Persistence",
            "Privilege Escalation",
            "Defense Evasion",
            "Credential Access",
            "Discovery",
            "Lateral Movement",
            "Collection",
            "Command and Control",
            "Exfiltration",
            "Impact",
        }
        for technique in MITRE_TECHNIQUES:
            for tactic in technique.tactics:
                assert tactic in valid_tactics, f"{technique.technique_id}: {tactic!r}"
