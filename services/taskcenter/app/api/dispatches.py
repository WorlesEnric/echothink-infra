from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..models.dispatches import Dispatch, DispatchAttempt
from ..schemas.dispatches import (
    DispatchAttemptCreate,
    DispatchAttemptResponse,
    DispatchCreate,
    DispatchDetailResponse,
    DispatchResponse,
    DispatchUpdate,
)


router = APIRouter(tags=["dispatches"])


async def _get_dispatch_or_404(session: AsyncSession, dispatch_id: UUID) -> Dispatch:
    dispatch = await session.get(Dispatch, dispatch_id)
    if dispatch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dispatch not found")
    return dispatch


@router.post("/", response_model=DispatchResponse, status_code=status.HTTP_201_CREATED)
async def create_dispatch(payload: DispatchCreate, session: AsyncSession = Depends(get_session)) -> Dispatch:
    dispatch = Dispatch(**payload.model_dump())
    session.add(dispatch)
    await session.commit()
    await session.refresh(dispatch)
    return dispatch


@router.get("/{dispatch_id}", response_model=DispatchDetailResponse)
async def get_dispatch(dispatch_id: UUID, session: AsyncSession = Depends(get_session)) -> DispatchDetailResponse:
    dispatch = await _get_dispatch_or_404(session, dispatch_id)
    attempts_result = await session.execute(
        select(DispatchAttempt)
        .where(DispatchAttempt.dispatch_id == dispatch_id)
        .order_by(DispatchAttempt.attempt_number.asc(), DispatchAttempt.started_at.asc())
    )
    attempts = [DispatchAttemptResponse.model_validate(item) for item in attempts_result.scalars().all()]
    return DispatchDetailResponse(dispatch=DispatchResponse.model_validate(dispatch), attempts=attempts)


@router.patch("/{dispatch_id}", response_model=DispatchResponse)
async def update_dispatch(
    dispatch_id: UUID,
    payload: DispatchUpdate,
    session: AsyncSession = Depends(get_session),
) -> Dispatch:
    dispatch = await _get_dispatch_or_404(session, dispatch_id)
    updates = payload.model_dump(exclude_unset=True)

    for field_name, value in updates.items():
        setattr(dispatch, field_name, value)

    dispatch.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(dispatch)
    return dispatch


@router.post("/{dispatch_id}/attempts", response_model=DispatchAttemptResponse, status_code=status.HTTP_201_CREATED)
async def create_dispatch_attempt(
    dispatch_id: UUID,
    payload: DispatchAttemptCreate,
    session: AsyncSession = Depends(get_session),
) -> DispatchAttempt:
    await _get_dispatch_or_404(session, dispatch_id)
    attempt = DispatchAttempt(dispatch_id=dispatch_id, **payload.model_dump(exclude_unset=True, exclude_none=True))
    session.add(attempt)
    await session.commit()
    await session.refresh(attempt)
    return attempt
