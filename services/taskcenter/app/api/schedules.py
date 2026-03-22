from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..models.dispatches import Schedule
from ..schemas.dispatches import ScheduleCreate, ScheduleResponse, ScheduleUpdate


router = APIRouter(tags=["schedules"])


async def _get_schedule_or_404(session: AsyncSession, schedule_id: UUID) -> Schedule:
    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    return schedule


@router.post("/", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED)
async def create_schedule(payload: ScheduleCreate, session: AsyncSession = Depends(get_session)) -> Schedule:
    schedule = Schedule(**payload.model_dump())
    session.add(schedule)
    await session.commit()
    await session.refresh(schedule)
    return schedule


@router.get("/", response_model=list[ScheduleResponse])
async def list_schedules(
    workspace_id: UUID = Query(...),
    enabled: bool | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[Schedule]:
    statement = select(Schedule).where(Schedule.workspace_id == workspace_id).order_by(Schedule.created_at.asc())
    if enabled is not None:
        statement = statement.where(Schedule.enabled.is_(enabled))
    result = await session.execute(statement)
    return list(result.scalars().all())


@router.get("/{schedule_id}", response_model=ScheduleResponse)
async def get_schedule(schedule_id: UUID, session: AsyncSession = Depends(get_session)) -> Schedule:
    return await _get_schedule_or_404(session, schedule_id)


@router.patch("/{schedule_id}", response_model=ScheduleResponse)
async def update_schedule(
    schedule_id: UUID,
    payload: ScheduleUpdate,
    session: AsyncSession = Depends(get_session),
) -> Schedule:
    schedule = await _get_schedule_or_404(session, schedule_id)
    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        setattr(schedule, field_name, value)

    schedule.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(schedule)
    return schedule
