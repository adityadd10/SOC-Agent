"""Loads `data/seed/{assets,users,mitre_techniques,playbooks,policies}.json`
(`generate_seed_data_main.py`'s output) into the live Postgres tables
(Modules M18-M21's Alembic migrations). Safe to re-run — upserts keyed on
the primary key (`context_engine/infrastructure/seed_loader.py`,
`knowledge/infrastructure/seed_loader.py`).
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from soc_platform.context_engine.infrastructure.seed_loader import (
    upsert_assets,
    upsert_mitre_techniques,
    upsert_users,
)
from soc_platform.knowledge.infrastructure.seed_loader import upsert_playbooks, upsert_policies
from soc_platform.platform_core.db import async_session_factory
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)

# Matches generate_seed_data_main.py's SEED_DIR — relative to the container's
# WORKDIR (/app), with data/ bind-mounted at runtime.
SEED_DIR = Path("data/seed")


async def main() -> None:
    configure_logging()

    assets = json.loads((SEED_DIR / "assets.json").read_text())
    users = json.loads((SEED_DIR / "users.json").read_text())
    techniques = json.loads((SEED_DIR / "mitre_techniques.json").read_text())
    playbooks = json.loads((SEED_DIR / "playbooks.json").read_text())
    policies = json.loads((SEED_DIR / "policies.json").read_text())

    async with async_session_factory() as session:
        await upsert_assets(session, assets)
        await upsert_users(session, users)
        await upsert_mitre_techniques(session, techniques)
        await upsert_playbooks(session, playbooks)
        await upsert_policies(session, policies)

    logger.info(
        "Loaded %d assets, %d users, %d MITRE techniques, %d playbooks, and %d policies from %s",
        len(assets),
        len(users),
        len(techniques),
        len(playbooks),
        len(policies),
        SEED_DIR,
    )


if __name__ == "__main__":
    asyncio.run(main())
