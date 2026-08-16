"""One-time generator for `data/seed/{assets,users,mitre_techniques,
playbooks,policies}.json` (Modules M18-M21). Reads
`generator/infrastructure/fixtures.py` — the same identity pool, hostnames,
and cloud account/project IDs the synthetic event generators (M13/M14)
already use — so a real event's `actor.user_id`, `actor.account_id`, or
`device.hostname` actually resolves against the seed asset/user directory
instead of the two silently drifting apart. The MITRE reference data comes
from `context_engine/infrastructure/mitre_techniques_reference.py` (M19) —
real ATT&CK data, not invented. Playbook/policy content comes from
`knowledge/infrastructure/seed_content.py` (M21) — real, hand-authored SOC
documents.

Run once, output committed as a versioned fixture (`data/README.md`'s "these
*are* meant to be versioned, unlike `generated/`") — re-run only when
`fixtures.py`'s identity/asset pool changes, then diff-review the result
before committing, the same discipline as any other hand-reviewed generated
artifact in this codebase (Alembic migrations, M4 §5).

`load_seed_data_main.py` is the separate script that actually inserts this
JSON into Postgres — kept apart so "what the seed data *is*" and "loading it
into a running stack" can be run independently (e.g. inspect/diff the JSON
without a live database at hand).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from soc_platform.context_engine.infrastructure.mitre_techniques_reference import (
    MITRE_TECHNIQUES,
)
from soc_platform.generator.infrastructure.fixtures import (
    AWS_ACCOUNTS,
    AZURE_SUBSCRIPTIONS,
    GCP_PROJECTS,
    IDENTITY_POOL,
    SERVERS,
    hostname_for,
)
from soc_platform.knowledge.infrastructure.seed_content import PLAYBOOKS, POLICIES, SeedContent

_ENV_BY_ACCOUNT_ENV = {
    "prod": "production",
    "staging": "staging",
    "dev": "development",
}
_CRITICALITY_BY_ACCOUNT_ENV = {
    "prod": "tier0",
    "staging": "tier2",
    "dev": "tier3",
}

# Server hostname prefix -> (criticality, account_env). Explicit map rather
# than a naming-convention rule, since "prod-db beats prod-web" is a real
# judgment call (databases are crown jewels; web tier isn't, even in prod),
# not something a generic prefix parse should decide.
_SERVER_PROFILES: dict[str, tuple[str, str]] = {
    "prod-web-01.corp.local": ("tier1", "prod"),
    "prod-db-01.corp.local": ("tier0", "prod"),
    "prod-app-02.corp.local": ("tier1", "prod"),
    "staging-web-01.corp.local": ("tier3", "staging"),
}


def build_assets() -> list[dict]:
    assets: list[dict] = []

    for account_id, env in AWS_ACCOUNTS:
        assets.append(
            {
                "id": account_id,
                "name": f"AWS Account {account_id} ({env})",
                "criticality": _CRITICALITY_BY_ACCOUNT_ENV[env],
                "owner": "platform-engineering",
                "environment": _ENV_BY_ACCOUNT_ENV[env],
                "tags": ["platform:aws", f"account_type:{env}"],
            }
        )

    for subscription_id, env in AZURE_SUBSCRIPTIONS:
        assets.append(
            {
                "id": subscription_id,
                "name": f"Azure Subscription {subscription_id} ({env})",
                "criticality": _CRITICALITY_BY_ACCOUNT_ENV[env],
                "owner": "platform-engineering",
                "environment": _ENV_BY_ACCOUNT_ENV[env],
                "tags": ["platform:azure", f"account_type:{env}"],
            }
        )

    for project_id, env in GCP_PROJECTS:
        assets.append(
            {
                "id": project_id,
                "name": f"GCP Project {project_id} ({env})",
                "criticality": _CRITICALITY_BY_ACCOUNT_ENV[env],
                "owner": "platform-engineering",
                "environment": _ENV_BY_ACCOUNT_ENV[env],
                "tags": ["platform:gcp", f"account_type:{env}"],
            }
        )

    for hostname in SERVERS:
        # KeyError here is deliberate, not defensive-programmed away: it
        # means fixtures.py grew a server this module doesn't know how to
        # tier yet — a silent fallback would just produce a wrong asset.
        criticality, account_env = _SERVER_PROFILES[hostname]
        assets.append(
            {
                "id": hostname,
                "name": hostname.removesuffix(".corp.local").replace("-", " ").title(),
                "criticality": criticality,
                "owner": "platform-engineering",
                "environment": _ENV_BY_ACCOUNT_ENV[account_env],
                "tags": ["asset_type:server"],
            }
        )

    for identity in IDENTITY_POOL:
        hostname = hostname_for(identity)
        assets.append(
            {
                "id": hostname,
                "name": f"Workstation — {identity.username}",
                "criticality": "tier2" if identity.is_privileged else "tier3",
                "owner": identity.department,
                "environment": "production",
                "tags": ["asset_type:workstation", f"department:{identity.department}"],
            }
        )

    return assets


def build_users() -> list[dict]:
    return [
        {
            "id": identity.user_id,
            "username": identity.username,
            "department": identity.department,
            "is_privileged": identity.is_privileged,
            "normal_locations": [identity.home_region],
            # Matches generator/infrastructure/fixtures.py's own
            # business_hours_timestamp() range (08:00-17:59 UTC-ish) — the
            # seed data and the synthetic "normal" events it's meant to
            # explain agree on what "normal hours" means.
            "normal_login_hours": {
                "start_hour_utc": 8,
                "end_hour_utc": 18,
                "timezone": "UTC",
            },
            "manager_id": None,
        }
        for identity in IDENTITY_POOL
    ]


def build_mitre_techniques() -> list[dict]:
    """Field names match `MitreTechniqueModel`'s columns (`id`, not
    `technique_id`) — the seed JSON's on-disk shape, not the domain
    dataclass's (`seed_loader.py`'s docstring explains why those differ).
    """
    return [
        {
            "id": technique.technique_id,
            "name": technique.name,
            "tactics": list(technique.tactics),
            "description": technique.description,
        }
        for technique in MITRE_TECHNIQUES
    ]


def _build_knowledge_documents(items: tuple[SeedContent, ...]) -> list[dict]:
    """Field names match `PlaybookModel`/`PolicyModel`'s columns. `id` is a
    UUID5 derived from `slug` (not a random UUID4) — re-running this
    generator produces the *same* ids every time, so re-generating the seed
    JSON doesn't churn every playbook/policy id on every run, the same
    stability goal as M18/M19's text-based ids for assets/users/techniques.
    """
    return [
        {
            "id": str(uuid.uuid5(uuid.NAMESPACE_URL, item.slug)),
            "title": item.title,
            "category": item.category,
            "version": 1,
            "is_active": True,
            "mitre_techniques": list(item.mitre_techniques),
            "content": item.content,
        }
        for item in items
    ]


#  Relative to the container's WORKDIR (/app), matching bulk_generate_main.py's
# OUTPUT_DIR convention — `data/` is bind-mounted at runtime
# (`-v "$(pwd)/../data:/app/data"`, data/README.md), not baked into the image.
SEED_DIR = Path("data/seed")


def main() -> None:
    SEED_DIR.mkdir(parents=True, exist_ok=True)

    assets = build_assets()
    users = build_users()
    techniques = build_mitre_techniques()
    playbooks = _build_knowledge_documents(PLAYBOOKS)
    policies = _build_knowledge_documents(POLICIES)

    (SEED_DIR / "assets.json").write_text(json.dumps(assets, indent=2) + "\n")
    (SEED_DIR / "users.json").write_text(json.dumps(users, indent=2) + "\n")
    (SEED_DIR / "mitre_techniques.json").write_text(json.dumps(techniques, indent=2) + "\n")
    (SEED_DIR / "playbooks.json").write_text(json.dumps(playbooks, indent=2) + "\n")
    (SEED_DIR / "policies.json").write_text(json.dumps(policies, indent=2) + "\n")

    print(
        f"Wrote {len(assets)} assets, {len(users)} users, {len(techniques)} MITRE "
        f"techniques, {len(playbooks)} playbooks, and {len(policies)} policies to {SEED_DIR}"
    )


if __name__ == "__main__":
    main()
