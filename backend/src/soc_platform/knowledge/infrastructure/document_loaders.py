"""Loads real content from Postgres into `SourceDocument`s ready for
`IngestKnowledgeDocsUseCase`. Three sources, all genuinely populated by the
time this module runs: `playbooks`/`policies` (this module's own seed data,
loaded via `seed_loader.py`) and `mitre_techniques` (Module M19's real
ATT&CK reference data, reused as-is rather than re-authored — every
technique already has a real name/description, which is exactly what a
`knowledge_docs` entry needs).

`analyst_note` documents are not loaded here — that table has no writer
until Module M31's human-approval flow exists, the same "don't build ahead
of what produces the data" call M20 made for incident history.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.context_engine.infrastructure.repository import (
    SqlAlchemyMitreTechniqueRepository,
)
from soc_platform.knowledge.domain.models import DocType, SourceDocument
from soc_platform.knowledge.infrastructure.models import PlaybookModel, PolicyModel


async def load_all_source_documents(session: AsyncSession) -> tuple[SourceDocument, ...]:
    documents: list[SourceDocument] = []
    documents.extend(await _load_playbooks(session))
    documents.extend(await _load_policies(session))
    documents.extend(await _load_mitre_techniques(session))
    return tuple(documents)


async def _load_playbooks(session: AsyncSession) -> list[SourceDocument]:
    result = await session.execute(select(PlaybookModel).where(PlaybookModel.is_active))
    return [
        SourceDocument(
            doc_id=str(row.id),
            doc_type=DocType.PLAYBOOK,
            title=row.title,
            content=row.content,
            mitre_techniques=tuple(row.mitre_techniques),
            is_active=row.is_active,
            version=row.version,
        )
        for row in result.scalars()
    ]


async def _load_policies(session: AsyncSession) -> list[SourceDocument]:
    result = await session.execute(select(PolicyModel).where(PolicyModel.is_active))
    return [
        SourceDocument(
            doc_id=str(row.id),
            doc_type=DocType.POLICY,
            title=row.title,
            content=row.content,
            mitre_techniques=tuple(row.mitre_techniques),
            is_active=row.is_active,
            version=row.version,
        )
        for row in result.scalars()
    ]


async def _load_mitre_techniques(session: AsyncSession) -> list[SourceDocument]:
    techniques = await SqlAlchemyMitreTechniqueRepository(session).list_all()
    return [
        SourceDocument(
            doc_id=technique.technique_id,
            doc_type=DocType.MITRE_TECHNIQUE,
            title=f"{technique.technique_id} — {technique.name}",
            content=(
                f"{technique.name} ({', '.join(technique.tactics)}). {technique.description}"
            ),
            mitre_techniques=(technique.technique_id,),
        )
        for technique in techniques
    ]
