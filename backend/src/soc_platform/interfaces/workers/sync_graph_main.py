"""CLI entrypoint for Module M22's Neo4j population: loads real
asset/user/technique/playbook nodes and derived `HAS_ACCESS_TO`/`SEEN_ON`
edges from Postgres (`knowledge/infrastructure/graph_data_loaders.py`) and
upserts them into Neo4j.

Reuses the backend-api Docker image with CMD overridden, same pattern as
every other worker in this package:

    python -m soc_platform.interfaces.workers.sync_graph_main
"""

from __future__ import annotations

import asyncio
import logging

from soc_platform.knowledge.application.sync_graph import SyncGraphUseCase
from soc_platform.knowledge.infrastructure.graph_data_loaders import (
    load_asset_nodes,
    load_has_access_to_edges,
    load_playbook_nodes,
    load_seen_on_edges,
    load_technique_nodes,
    load_user_nodes,
)
from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.db import async_session_factory
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)


async def main() -> None:
    configure_logging()
    settings = get_settings()

    async with async_session_factory() as session:
        assets = await load_asset_nodes(session)
        users = await load_user_nodes(session)
        techniques = await load_technique_nodes(session)
        playbooks = await load_playbook_nodes(session)
        has_access_to_edges = await load_has_access_to_edges(session)
        seen_on_edges = await load_seen_on_edges(session)

    logger.info(
        "Loaded from Postgres: %d assets, %d users, %d techniques, %d playbooks, "
        "%d HAS_ACCESS_TO edges, %d SEEN_ON edges",
        len(assets),
        len(users),
        len(techniques),
        len(playbooks),
        len(has_access_to_edges),
        len(seen_on_edges),
    )

    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        use_case = SyncGraphUseCase(graph_store)
        result = await use_case.sync(
            assets=assets,
            users=users,
            techniques=techniques,
            playbooks=playbooks,
            has_access_to_edges=has_access_to_edges,
            seen_on_edges=seen_on_edges,
        )
    finally:
        await graph_store.close()

    logger.info("Synced to Neo4j: %s", result)


if __name__ == "__main__":
    asyncio.run(main())
