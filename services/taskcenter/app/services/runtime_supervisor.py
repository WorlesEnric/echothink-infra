from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.dispatches import Dispatch, DispatchAttempt
from ..models.tasks import Task


TASK_ACTIVE_STATES = {
    "draft",
    "ready",
    "scheduled",
    "dispatched",
    "running",
    "blocked",
    "awaiting_human",
    "awaiting_agent",
}
TASK_TERMINAL_STATES = {"succeeded", "failed", "cancelled"}
CLAWCLUSTER_EVENT_TO_STATE = {
    "task_run.completed": "succeeded",
    "task_run.failed": "failed",
    "task_run.cancelled": "cancelled",
    "dispatch.completed": "succeeded",
    "dispatch.failed": "failed",
    "dispatch.cancelled": "cancelled",
}
OUTLINE_EVENT_TO_TASK_TYPES = {
    "documents.create": {"outline.document.create", "outline.document.create.execute"},
    "documents.update": {"outline.document.update", "outline.document.update.execute"},
    "documents.delete": {"outline.document.delete", "outline.document.delete.execute"},
    "documents.archive": {"outline.document.archive", "outline.document.archive.execute"},
}


class RuntimeSupervisor:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def mark_dispatch_submitted(
        self,
        dispatch: Dispatch,
        *,
        transport: str,
        response_json: dict[str, Any] | None = None,
    ) -> None:
        dispatch.state = "queued"
        dispatch.updated_at = datetime.now(timezone.utc)
        dispatch.payload_json = self._with_runtime_metadata(
            dispatch.payload_json,
            transport=transport,
            response_json=response_json,
        )
        await self.session.flush()

    async def mark_dispatch_started(self, dispatch: Dispatch) -> None:
        now = datetime.now(timezone.utc)
        dispatch.state = "running"
        dispatch.updated_at = now
        task = await self.session.get(Task, dispatch.task_id)
        if task is not None and task.state not in TASK_TERMINAL_STATES:
            task.state = "running"
            task.updated_at = now
        await self.session.flush()

    async def mark_dispatch_acknowledged(
        self,
        dispatch: Dispatch,
        attempt: DispatchAttempt,
        result: dict[str, Any],
    ) -> None:
        now = datetime.now(timezone.utc)
        attempt.status = "acknowledged"
        attempt.response_json = result
        attempt.completed_at = now

        task = await self.session.get(Task, dispatch.task_id)
        if dispatch.target == "human":
            dispatch.state = "awaiting_human"
            if task is not None and task.state not in TASK_TERMINAL_STATES:
                task.state = "awaiting_human"
                task.updated_at = now
        else:
            dispatch.state = "running"
            if task is not None and task.state not in TASK_TERMINAL_STATES:
                task.state = "running"
                task.updated_at = now

        dispatch.updated_at = now
        await self.session.flush()

    async def mark_dispatch_succeeded(
        self,
        dispatch: Dispatch,
        attempt: DispatchAttempt | None = None,
        result: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        if attempt is not None:
            attempt.status = "completed"
            attempt.response_json = result or {}
            attempt.completed_at = now

        dispatch.state = "succeeded"
        dispatch.updated_at = now
        task = await self.session.get(Task, dispatch.task_id)
        if task is not None:
            task.state = "succeeded"
            task.updated_at = now
        await self.session.flush()
        if task is not None:
            await self._refresh_parent_state(task.parent_task_id)

    async def mark_dispatch_failed(
        self,
        dispatch: Dispatch,
        error: Exception | str,
        attempt: DispatchAttempt | None = None,
        *,
        result: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        message = str(error)
        if attempt is not None:
            attempt.status = "failed"
            attempt.error_message = message
            attempt.response_json = result or {}
            attempt.completed_at = now

        dispatch.state = "failed"
        dispatch.updated_at = now
        task = await self.session.get(Task, dispatch.task_id)
        if task is not None:
            task.state = "failed"
            task.updated_at = now
        await self.session.flush()
        if task is not None:
            await self._refresh_parent_state(task.parent_task_id)

    async def mark_dispatch_cancelled(
        self,
        dispatch: Dispatch,
        *,
        result: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        dispatch.state = "cancelled"
        dispatch.updated_at = now
        dispatch.payload_json = self._with_runtime_metadata(dispatch.payload_json, response_json=result)
        task = await self.session.get(Task, dispatch.task_id)
        if task is not None:
            task.state = "cancelled"
            task.updated_at = now
        await self.session.flush()
        if task is not None:
            await self._refresh_parent_state(task.parent_task_id)

    async def mark_dispatch_awaiting_human(
        self,
        dispatch: Dispatch,
        *,
        result: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        dispatch.state = "awaiting_human"
        dispatch.updated_at = now
        dispatch.payload_json = self._with_runtime_metadata(dispatch.payload_json, response_json=result)
        task = await self.session.get(Task, dispatch.task_id)
        if task is not None and task.state not in TASK_TERMINAL_STATES:
            task.state = "awaiting_human"
            task.updated_at = now
        await self.session.flush()

    async def mark_dispatch_blocked(
        self,
        dispatch: Dispatch,
        *,
        result: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        dispatch.state = "blocked"
        dispatch.updated_at = now
        dispatch.payload_json = self._with_runtime_metadata(dispatch.payload_json, response_json=result)
        task = await self.session.get(Task, dispatch.task_id)
        if task is not None and task.state not in TASK_TERMINAL_STATES:
            task.state = "blocked"
            task.updated_at = now
        await self.session.flush()

    async def apply_clawcluster_event(self, payload: dict[str, Any]) -> bool:
        dispatch_id = payload.get("dispatch_id")
        event_type = payload.get("event_type")
        if not dispatch_id or not event_type:
            return False

        dispatch = await self.session.get(Dispatch, UUID(str(dispatch_id)))
        if dispatch is None:
            return False

        result = {"clawcluster_event": payload}
        if event_type == "dispatch.accepted":
            dispatch.payload_json = self._with_runtime_metadata(dispatch.payload_json, response_json=result)
            await self.session.flush()
        elif event_type == "dispatch.started":
            await self.mark_dispatch_started(dispatch)
            dispatch.payload_json = self._with_runtime_metadata(dispatch.payload_json, response_json=result)
            await self.session.flush()
        elif event_type == "dispatch.awaiting_approval":
            await self.mark_dispatch_awaiting_human(dispatch, result=result)
        elif event_type == "dispatch.progress":
            dispatch.payload_json = self._with_runtime_metadata(dispatch.payload_json, response_json=result)
            await self.session.flush()
        elif event_type == "dispatch.publish_state":
            await self.mark_dispatch_blocked(dispatch, result=result)
        elif event_type in CLAWCLUSTER_EVENT_TO_STATE:
            state = CLAWCLUSTER_EVENT_TO_STATE[event_type]
            if state == "succeeded":
                await self.mark_dispatch_succeeded(dispatch, result=result)
            elif state == "cancelled":
                await self.mark_dispatch_cancelled(dispatch, result=result)
            else:
                await self.mark_dispatch_failed(dispatch, "clawcluster task_run failed", result=result)
        else:
            return False

        await self.session.commit()
        return True

    async def apply_outline_event(self, payload: dict[str, Any]) -> bool:
        event_name = payload.get("event")
        model = payload.get("model") or {}
        document_id = model.get("id")
        team_id = payload.get("teamId")
        if not document_id or not team_id or event_name not in OUTLINE_EVENT_TO_TASK_TYPES:
            return False

        task_result = await self.session.execute(
            select(Task).where(
                Task.workspace_id == UUID(str(team_id)),
                Task.state.in_(tuple(TASK_ACTIVE_STATES)),
            )
        )
        matched_tasks = []
        allowed_task_types = OUTLINE_EVENT_TO_TASK_TYPES[event_name]
        for task in task_result.scalars().all():
            task_context = dict(task.context_json or {})
            if task_context.get("document_id") != document_id:
                continue
            if task.task_type in allowed_task_types or task_context.get("action") == event_name:
                matched_tasks.append(task)

        if not matched_tasks:
            return False

        dispatch_result = await self.session.execute(
            select(Dispatch).where(
                Dispatch.task_id.in_([task.id for task in matched_tasks]),
                Dispatch.state.in_(("queued", "running", "dispatched")),
            )
        )
        for dispatch in dispatch_result.scalars().all():
            await self.mark_dispatch_succeeded(dispatch, result={"outline_event": payload})

        await self.session.commit()
        return True

    async def apply_hatchet_status(
        self,
        dispatch: Dispatch,
        status: str,
        response_json: dict[str, Any] | None = None,
    ) -> bool:
        normalized = status.upper().strip()
        if normalized == "RUNNING":
            await self.mark_dispatch_started(dispatch)
            return True
        if normalized == "FAILED":
            await self.mark_dispatch_failed(
                dispatch,
                "Hatchet workflow run failed",
                result=response_json,
            )
            return True
        if normalized == "CANCELLED":
            await self.mark_dispatch_cancelled(dispatch, result=response_json)
            return True
        if normalized == "COMPLETED" and dispatch.target == "hatchet":
            await self.mark_dispatch_succeeded(dispatch, result=response_json)
            return True
        return False

    def _with_runtime_metadata(
        self,
        payload_json: dict[str, Any] | None,
        *,
        transport: str | None = None,
        response_json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = dict(payload_json or {})
        runtime = dict(payload.get("runtime") or {})
        if transport:
            runtime["transport"] = transport
        if response_json:
            run_id = (
                response_json.get("workflow_run_id")
                or response_json.get("run_id")
                or response_json.get("id")
            )
            if run_id:
                runtime["hatchet_run_id"] = run_id
            runtime["submit_response"] = response_json
        payload["runtime"] = runtime
        return payload

    async def _refresh_parent_state(self, parent_task_id: UUID | None) -> None:
        if parent_task_id is None:
            return

        parent = await self.session.get(Task, parent_task_id)
        if parent is None:
            return

        siblings_result = await self.session.execute(
            select(Task).where(Task.parent_task_id == parent_task_id).order_by(Task.created_at.asc())
        )
        siblings = siblings_result.scalars().all()
        if not siblings:
            return

        now = datetime.now(timezone.utc)
        if any(task.state in {"failed", "cancelled"} for task in siblings):
            parent.state = "failed"
        elif all(task.state == "succeeded" for task in siblings):
            parent.state = "succeeded"
        elif any(task.state in {"running", "awaiting_human", "awaiting_agent", "dispatched"} for task in siblings):
            parent.state = "running"
        elif any(task.state == "ready" for task in siblings):
            parent.state = "blocked"
        else:
            parent.state = "draft"

        parent.updated_at = now
        await self.session.flush()
        if parent.state in TASK_TERMINAL_STATES:
            await self._refresh_parent_state(parent.parent_task_id)
