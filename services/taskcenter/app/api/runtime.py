from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..schemas.runtime import EventIntakeResponse, RuntimeIntakeRequest, RuntimeIntakeResponse, RuntimeTickResponse
from ..services.runtime_coordinator import RuntimeCoordinator
from ..services.task_intake import TaskIntakeService


router = APIRouter(tags=["runtime"])


@router.post("/tick", response_model=RuntimeTickResponse)
async def runtime_tick(
    workspace_id: UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> RuntimeTickResponse:
    return await RuntimeCoordinator(session).run_once(workspace_id=workspace_id)


@router.post("/intake", response_model=RuntimeIntakeResponse, status_code=status.HTTP_201_CREATED)
async def intake_task(
    payload: RuntimeIntakeRequest,
    session: AsyncSession = Depends(get_session),
) -> RuntimeIntakeResponse:
    return await TaskIntakeService(session).intake_request(payload)


@router.post("/intake/events/{event_id}", response_model=EventIntakeResponse, status_code=status.HTTP_201_CREATED)
async def intake_event(
    event_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> EventIntakeResponse:
    try:
        response = await TaskIntakeService(session).intake_event(event_id)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error

    return EventIntakeResponse(created_task_ids=response.task_ids)
