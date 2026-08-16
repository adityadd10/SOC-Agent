"""Async-aware Alembic environment. Migrations run synchronously by design
(docs/architecture/04-postgres-schema.md §5) — this is the standard SQLAlchemy
pattern for running Alembic against an async engine (wrap the sync migration
logic in `connection.run_sync`), not a workaround; migrations are a deploy-time
operation, not a request-time one, so they don't need to be async.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

# Import each module's ORM models here as they're added, so `Base.metadata` —
# and therefore `alembic revision --autogenerate` — actually sees their tables.
from soc_platform.context_engine.infrastructure import (
    models as context_engine_models,  # noqa: F401
)
from soc_platform.events.infrastructure import models  # noqa: F401
from soc_platform.incidents.infrastructure import models as incidents_models  # noqa: F401
from soc_platform.knowledge.infrastructure import models as knowledge_models  # noqa: F401
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.db import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Single source of truth for the DB URL — Settings, not a second copy in alembic.ini.
config.set_main_option("sqlalchemy.url", get_settings().database_url)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
