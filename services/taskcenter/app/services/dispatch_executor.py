from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.dispatches import Dispatch, DispatchAttempt


class DispatchExecutor:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def execute(self, dispatch: Dispatch) -> DispatchAttempt:
        """Execute a dispatch by routing it to the configured target."""
        attempt = DispatchAttempt(
            dispatch_id=dispatch.id,
            attempt_number=await self._next_attempt_number(dispatch.id),
            status="sent",
        )
        self.session.add(attempt)

        try:
            if dispatch.target == "clawcluster":
                result = await self._dispatch_to_clawcluster(dispatch)
            elif dispatch.target == "n8n":
                result = await self._dispatch_to_n8n(dispatch)
            elif dispatch.target == "hatchet":
                result = await self._dispatch_to_hatchet(dispatch)
            elif dispatch.target == "human":
                result = await self._dispatch_to_human(dispatch)
            else:
                raise ValueError(f"Unknown target: {dispatch.target}")

            attempt.status = "acknowledged"
            attempt.response_json = result
            attempt.completed_at = datetime.now(timezone.utc)
            dispatch.state = "dispatched"
            dispatch.updated_at = datetime.now(timezone.utc)
        except Exception as error:
            attempt.status = "failed"
            attempt.error_message = str(error)
            attempt.completed_at = datetime.now(timezone.utc)
            dispatch.state = "failed"
            dispatch.updated_at = datetime.now(timezone.utc)

        await self.session.flush()
        return attempt

    async def _dispatch_to_clawcluster(self, dispatch: Dispatch) -> dict:
        """Send a dispatch to the ClawCluster task-center bridge."""
        payload = {
            "task_id": str(dispatch.task_id),
            "dispatch_id": str(dispatch.id),
            "workspace_id": str(dispatch.workspace_id),
            "execution_family": dispatch.execution_family,
            **(dispatch.payload_json or {}),
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "http://clawcluster-bridge:8080/api/v1/dispatches",
                json=payload,
                timeout=30.0,
            )
            response.raise_for_status()
            return response.json()

    async def _dispatch_to_n8n(self, dispatch: Dispatch) -> dict:
        """Send a dispatch to the configured n8n webhook."""
        webhook_url = (dispatch.payload_json or {}).get(
            "n8n_webhook_url",
            "http://n8n:5678/webhook/taskcenter",
        )
        async with httpx.AsyncClient() as client:
            response = await client.post(webhook_url, json=dispatch.payload_json, timeout=30.0)
            response.raise_for_status()
            return response.json()

    async def _dispatch_to_hatchet(self, dispatch: Dispatch) -> dict:
        """Submit a dispatch to Hatchet via the Hatchet client."""
        from .hatchet_client import HatchetClient

        client = HatchetClient()
        return await client.submit_workflow(
            workflow_name=(dispatch.payload_json or {}).get("workflow_name", "taskcenter-dispatch"),
            input_data=dispatch.payload_json,
        )

    async def _dispatch_to_human(self, dispatch: Dispatch) -> dict:
        """Record a human-targeted dispatch without calling an external system."""
        return {"status": "queued_for_human", "dispatch_id": str(dispatch.id)}

    async def _next_attempt_number(self, dispatch_id: UUID) -> int:
        result = await self.session.execute(
            select(func.coalesce(func.max(DispatchAttempt.attempt_number), 0)).where(
                DispatchAttempt.dispatch_id == dispatch_id
            )
        )
        return int(result.scalar_one()) + 1
