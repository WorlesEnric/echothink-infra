from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..models.entities import Entity
from ..models.events import Event, EventEntity
from ..schemas.entities import EntityResponse
from ..schemas.events import EventDetailResponse, EventLinkedEntityResponse, EventResponse, ObservationEnvelope
from ..config import settings
from ..services.graphiti_projector import GraphitiProjector
from ..services.task_intake import TaskIntakeService


router = APIRouter(tags=["events"])


async def _get_event_or_404(session: AsyncSession, event_id: UUID) -> Event:
    event = await session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return event


@router.post("/ingest", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
async def ingest_event(payload: ObservationEnvelope, session: AsyncSession = Depends(get_session)) -> Event:
    from ..services.observation_processor import ObservationProcessor

    processor = ObservationProcessor(session)
    event, entity = await processor.process(payload)

    if settings.AUTO_PROJECT_GRAPHITI:
        await GraphitiProjector().project_event(entity, event)
    await TaskIntakeService(session).maybe_auto_intake(event)
    return event


@router.get("/", response_model=list[EventResponse])
async def list_events(
    workspace_id: UUID = Query(...),
    source_component: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[Event]:
    statement = select(Event).where(Event.workspace_id == workspace_id)
    if source_component:
        statement = statement.where(Event.source_component == source_component)
    statement = statement.order_by(Event.observed_at.desc())
    result = await session.execute(statement)
    return list(result.scalars().all())


@router.get("/{event_id}", response_model=EventDetailResponse)
async def get_event(event_id: UUID, session: AsyncSession = Depends(get_session)) -> EventDetailResponse:
    event = await _get_event_or_404(session, event_id)
    result = await session.execute(
        select(EventEntity, Entity)
        .join(Entity, EventEntity.entity_id == Entity.id)
        .where(EventEntity.event_id == event_id)
        .order_by(EventEntity.role.asc())
    )
    linked_entities = [
        EventLinkedEntityResponse(entity=EntityResponse.model_validate(entity), role=event_entity.role)
        for event_entity, entity in result.all()
    ]
    return EventDetailResponse(event=EventResponse.model_validate(event), entities=linked_entities)
