from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..models.actors import Actor
from ..schemas.actors import ActorCreate, ActorResponse, ActorUpdate


router = APIRouter(tags=["actors"])


async def _get_actor_or_404(session: AsyncSession, actor_id: UUID) -> Actor:
    actor = await session.get(Actor, actor_id)
    if actor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Actor not found")
    return actor


@router.post("/", response_model=ActorResponse, status_code=status.HTTP_201_CREATED)
async def create_actor(payload: ActorCreate, session: AsyncSession = Depends(get_session)) -> Actor:
    actor = Actor(**payload.model_dump())
    session.add(actor)
    await session.commit()
    await session.refresh(actor)
    return actor


@router.get("/{actor_id}", response_model=ActorResponse)
async def get_actor(actor_id: UUID, session: AsyncSession = Depends(get_session)) -> Actor:
    return await _get_actor_or_404(session, actor_id)


@router.get("/", response_model=list[ActorResponse])
async def list_actors(
    workspace_id: UUID = Query(...),
    session: AsyncSession = Depends(get_session),
) -> list[Actor]:
    statement = select(Actor).where(Actor.workspace_id == workspace_id).order_by(Actor.created_at.desc())
    result = await session.execute(statement)
    return list(result.scalars().all())


@router.patch("/{actor_id}", response_model=ActorResponse)
async def update_actor(
    actor_id: UUID,
    payload: ActorUpdate,
    session: AsyncSession = Depends(get_session),
) -> Actor:
    actor = await _get_actor_or_404(session, actor_id)
    updates = payload.model_dump(exclude_unset=True)

    for field_name, value in updates.items():
        setattr(actor, field_name, value)

    actor.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(actor)
    return actor
