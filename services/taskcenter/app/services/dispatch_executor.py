from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models.dispatches import Dispatch, DispatchAttempt
from .outline_executor import OutlineExecutor
from .runtime_supervisor import RuntimeSupervisor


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
        supervisor = RuntimeSupervisor(self.session)

        try:
            if dispatch.target == "clawcluster":
                result = await self._dispatch_to_clawcluster(dispatch)
                await supervisor.mark_dispatch_acknowledged(dispatch, attempt, result)
            elif dispatch.target == "n8n":
                result = await self._dispatch_to_n8n(dispatch)
                await supervisor.mark_dispatch_acknowledged(dispatch, attempt, result)
            elif dispatch.target == "hatchet":
                result = await self._dispatch_to_hatchet(dispatch)
                await supervisor.mark_dispatch_succeeded(dispatch, attempt, result)
            elif dispatch.target == "human":
                result = await self._dispatch_to_human(dispatch)
                await supervisor.mark_dispatch_acknowledged(dispatch, attempt, result)
            else:
                raise ValueError(f"Unknown target: {dispatch.target}")
        except Exception as error:
            await supervisor.mark_dispatch_failed(dispatch, error, attempt)

        await self.session.flush()
        return attempt

    async def _dispatch_to_clawcluster(self, dispatch: Dispatch) -> dict:
        """Send a dispatch to the ClawCluster task-center bridge."""
        payload = dict(dispatch.payload_json or {})
        payload.update(
            {
                "task_id": str(dispatch.task_id),
                "dispatch_id": str(dispatch.id),
                "workspace_id": str(dispatch.workspace_id),
                "execution_family": dispatch.execution_family,
            }
        )
        async with httpx.AsyncClient() as client:
            response = await client.post(
                settings.CLAWCLUSTER_BRIDGE_URL,
                json=payload,
                timeout=30.0,
            )
            response.raise_for_status()
            return response.json()

    async def _dispatch_to_n8n(self, dispatch: Dispatch) -> dict:
        """Send a dispatch to the configured n8n webhook."""
        payload = dict(dispatch.payload_json or {})
        payload.update(
            {
                "task_id": str(dispatch.task_id),
                "dispatch_id": str(dispatch.id),
                "workspace_id": str(dispatch.workspace_id),
                "execution_family": dispatch.execution_family,
            }
        )
        context_json = payload.get("context") or {}
        webhook_url = context_json.get(
            "n8n_webhook_url",
            "http://n8n:5678/webhook/taskcenter",
        )
        async with httpx.AsyncClient() as client:
            response = await client.post(webhook_url, json=payload, timeout=30.0)
            response.raise_for_status()
            return response.json()

    async def _dispatch_to_hatchet(self, dispatch: Dispatch) -> dict:
        """Execute a direct durable action inside the Hatchet worker runtime."""
        context_json = dict((dispatch.payload_json or {}).get("context") or {})
        action = context_json.get("action")
        if not action:
            raise RuntimeError("Hatchet direct action dispatch is missing context.action")

        executor = OutlineExecutor()
        return await executor.execute(action=action, payload=context_json)

    async def _dispatch_to_human(self, dispatch: Dispatch) -> dict:
        """Record a human-targeted dispatch without calling an external system."""
        return {
            "status": "queued_for_human",
            "dispatch_id": str(dispatch.id),
            "task_id": str(dispatch.task_id),
            "title": (dispatch.payload_json or {}).get("title"),
            "objective": (dispatch.payload_json or {}).get("objective"),
        }

    async def _next_attempt_number(self, dispatch_id: UUID) -> int:
        result = await self.session.execute(
            select(func.coalesce(func.max(DispatchAttempt.attempt_number), 0)).where(
                DispatchAttempt.dispatch_id == dispatch_id
            )
        )
        return int(result.scalar_one()) + 1
