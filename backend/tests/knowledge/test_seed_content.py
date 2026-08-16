"""Guards `seed_content.py`'s playbook/policy content the same way
M18/M19 guarded assets/users/MITRE reference data: every technique ID a
playbook/policy claims relevance to must be a real, known technique — a
typo'd or invented ID here would silently produce a `knowledge_docs` entry
whose `mitre_techniques` filter never matches anything real.
"""

from __future__ import annotations

from soc_platform.context_engine.infrastructure.mitre_techniques_reference import (
    MITRE_TECHNIQUES,
)
from soc_platform.knowledge.infrastructure.seed_content import PLAYBOOKS, POLICIES

_KNOWN_TECHNIQUE_IDS = {t.technique_id for t in MITRE_TECHNIQUES}


class TestSeedContent:
    def test_every_playbook_technique_id_is_a_known_technique(self) -> None:
        for playbook in PLAYBOOKS:
            for technique_id in playbook.mitre_techniques:
                assert technique_id in _KNOWN_TECHNIQUE_IDS, (
                    f"{playbook.slug} references unknown technique {technique_id!r}"
                )

    def test_every_policy_technique_id_is_a_known_technique(self) -> None:
        for policy in POLICIES:
            for technique_id in policy.mitre_techniques:
                assert technique_id in _KNOWN_TECHNIQUE_IDS, (
                    f"{policy.slug} references unknown technique {technique_id!r}"
                )

    def test_slugs_are_unique(self) -> None:
        slugs = [item.slug for item in (*PLAYBOOKS, *POLICIES)]
        assert len(slugs) == len(set(slugs))

    def test_every_document_has_substantial_content(self) -> None:
        # Not a strict word-count requirement — just a floor that catches an
        # accidentally truncated or placeholder document.
        for item in (*PLAYBOOKS, *POLICIES):
            assert len(item.content.split()) >= 100, f"{item.slug} looks too short"
