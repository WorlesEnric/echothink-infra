from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..models.entities import Entity, EntityAlias
from ..schemas.entities import (
    EntityAliasCreate,
    EntityAliasResponse,
    EntityCreate,
    EntityDetailResponse,
    EntityResponse,
    EntitySearchRequest,
    EntitySearchResult,
    EntityUpdate,
)


router = APIRouter(tags=["entities"])


async def _get_entity_or_404(session: AsyncSession, entity_id: UUID) -> Entity:
    entity = await session.get(Entity, entity_id)
    if entity is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entity not found")
    return entity


@router.post("/", response_model=EntityResponse, status_code=status.HTTP_201_CREATED)
async def create_entity(payload: EntityCreate, session: AsyncSession = Depends(get_session)) -> Entity:
    entity = Entity(**payload.model_dump())
    session.add(entity)
    await session.commit()
    await session.refresh(entity)
    return entity


@router.get("/{entity_id}", response_model=EntityDetailResponse)
async def get_entity(entity_id: UUID, session: AsyncSession = Depends(get_session)) -> EntityDetailResponse:
    entity = await _get_entity_or_404(session, entity_id)
    aliases_result = await session.execute(
        select(EntityAlias).where(EntityAlias.entity_id == entity_id).order_by(EntityAlias.is_primary.desc(), EntityAlias.created_at.asc())
    )
    aliases = list(aliases_result.scalars().all())
    return EntityDetailResponse(
        entity=EntityResponse.model_validate(entity),
        aliases=[EntityAliasResponse.model_validate(alias) for alias in aliases],
    )


@router.get("/", response_model=list[EntityResponse])
async def list_entities(
    workspace_id: UUID = Query(...),
    ontology_type: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[Entity]:
    statement = select(Entity).where(Entity.workspace_id == workspace_id)
    if ontology_type:
        statement = statement.where(Entity.ontology_type == ontology_type)
    statement = statement.order_by(Entity.created_at.desc())
    result = await session.execute(statement)
    return list(result.scalars().all())


@router.patch("/{entity_id}", response_model=EntityResponse)
async def update_entity(
    entity_id: UUID,
    payload: EntityUpdate,
    session: AsyncSession = Depends(get_session),
) -> Entity:
    entity = await _get_entity_or_404(session, entity_id)
    updates = payload.model_dump(exclude_unset=True)

    for field_name, value in updates.items():
        setattr(entity, field_name, value)

    entity.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(entity)
    return entity


@router.post("/{entity_id}/aliases", response_model=EntityAliasResponse, status_code=status.HTTP_201_CREATED)
async def add_alias(
    entity_id: UUID,
    payload: EntityAliasCreate,
    session: AsyncSession = Depends(get_session),
) -> EntityAlias:
    await _get_entity_or_404(session, entity_id)
    alias = EntityAlias(entity_id=entity_id, **payload.model_dump())
    session.add(alias)
    await session.commit()
    await session.refresh(alias)
    return alias


@router.post("/search", response_model=list[EntitySearchResult])
async def search_entities(
    payload: EntitySearchRequest,
    session: AsyncSession = Depends(get_session),
) -> list[EntitySearchResult]:
    query = payload.query.strip()
    if not query or payload.limit <= 0:
        return []

    filters = [Entity.workspace_id == payload.workspace_id]
    if payload.ontology_type:
        filters.append(Entity.ontology_type == payload.ontology_type)

    pattern = f"%{query}%"
    canonical_result = await session.execute(
        select(Entity).where(*filters, Entity.canonical_name.ilike(pattern)).order_by(Entity.canonical_name.asc())
    )
    alias_result = await session.execute(
        select(Entity)
        .join(EntityAlias, EntityAlias.entity_id == Entity.id)
        .where(*filters, EntityAlias.alias_value.ilike(pattern))
        .order_by(Entity.canonical_name.asc())
    )

    combined: dict[UUID, EntitySearchResult] = {}
    for entity in canonical_result.scalars().all():
        combined[entity.id] = EntitySearchResult(
            entity=EntityResponse.model_validate(entity),
            score=1.0,
            matched_field="canonical_name",
        )

    for entity in alias_result.scalars().all():
        combined.setdefault(
            entity.id,
            EntitySearchResult(
                entity=EntityResponse.model_validate(entity),
                score=0.8,
                matched_field="alias_value",
            ),
        )

    ranked = sorted(combined.values(), key=lambda item: (-item.score, item.entity.canonical_name.lower()))
    return ranked[: payload.limit]
