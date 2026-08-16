"""Composition root — the only place concrete infrastructure implementations get
bound to the interfaces (Protocols) other layers depend on
(docs/architecture/02-folder-structure.md §3).

As each bounded-context module is built, its DI wiring is added here as a new
`Container` field constructed from a concrete infrastructure class but exposed
only through its port/interface type — e.g. Module M23 will add something like:

    memory_manager: MemoryManagerPort  # bound to the concrete Qdrant+Neo4j-backed
                                        # implementation, but every consumer only
                                        # ever sees the Protocol type

Kept intentionally minimal in M9: only what actually exists (settings, DB engine
and session factory) is wired. Adding speculative fields for modules that don't
exist yet would just be dead code pretending to be architecture.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from soc_platform.platform_core.config import Settings, get_settings
from soc_platform.platform_core.db import async_session_factory, engine


@dataclass
class Container:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker


def build_container() -> Container:
    return Container(
        settings=get_settings(),
        engine=engine,
        session_factory=async_session_factory,
    )
