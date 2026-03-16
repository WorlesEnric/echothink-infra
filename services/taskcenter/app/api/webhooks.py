from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..adapters.base import BaseAdapter
from ..adapters.clawcluster import ClawClusterAdapter
from ..adapters.gitlab import GitLabAdapter
from ..adapters.outline import OutlineAdapter
from ..database import get_session
from ..services.observation_processor import ObservationProcessor


router = APIRouter(tags=["webhooks"])
logger = logging.getLogger(__name__)


async def _process_webhook(
    adapter: BaseAdapter,
    payload: dict[str, Any],
    headers: dict[str, Any],
    session: AsyncSession,
) -> list[str]:
    processed_event_ids: list[str] = []
    processor = ObservationProcessor(session)

    try:
        envelopes = adapter.normalize(payload, headers=headers)
    except Exception:
        logger.exception("Failed to normalize %s webhook", adapter.source_component)
        return processed_event_ids

    for envelope in envelopes:
        try:
            event, _ = await processor.process(envelope)
        except Exception:
            logger.exception(
                "Failed to process %s webhook envelope for native id %s",
                adapter.source_component,
                envelope.source_native_id,
            )
            continue

        processed_event_ids.append(str(event.id))

    return processed_event_ids


@router.post("/outline")
async def outline_webhook(
    payload: dict[str, Any],
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> list[str]:
    return await _process_webhook(OutlineAdapter(), payload, dict(request.headers), session)


@router.post("/gitlab")
async def gitlab_webhook(
    payload: dict[str, Any],
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> list[str]:
    return await _process_webhook(GitLabAdapter(), payload, dict(request.headers), session)


@router.post("/clawcluster")
async def clawcluster_webhook(
    payload: dict[str, Any],
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> list[str]:
    return await _process_webhook(ClawClusterAdapter(), payload, dict(request.headers), session)
