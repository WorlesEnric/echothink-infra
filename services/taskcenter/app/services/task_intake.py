from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models.events import Event, EventEntity
from ..models.tasks import Task, TaskEdge, TaskEntity
from ..schemas.runtime import IntakeSubtaskCreate, RuntimeIntakeRequest, RuntimeIntakeResponse


class TaskIntakeService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def intake_request(self, request: RuntimeIntakeRequest) -> RuntimeIntakeResponse:
        root_state = request.state
        subtask_specs = list(request.subtasks)
        if request.auto_decompose and not subtask_specs:
            subtask_specs = self._outline_template_specs(request)
            if subtask_specs:
                root_state = "running"

        root_task = Task(
            workspace_id=request.workspace_id,
            title=request.title,
            objective=request.objective,
            task_type=request.task_type,
            state=root_state,
            priority=request.priority,
            requested_by_actor_id=request.requested_by_actor_id,
            assigned_execution_family=request.assigned_execution_family,
            approval_policy=request.approval_policy,
            success_mode=request.success_mode,
            context_json=self._root_context(request),
        )
        self.session.add(root_task)
        await self.session.flush()

        await self._link_entities(root_task.id, request.linked_entity_ids)

        task_ids = [root_task.id]
        edge_ids: list[UUID] = []

        if subtask_specs:
            key_to_task_id: dict[str, UUID] = {}
            for subtask in subtask_specs:
                task = Task(
                    workspace_id=request.workspace_id,
                    parent_task_id=root_task.id,
                    title=subtask.title,
                    objective=subtask.objective,
                    task_type=subtask.task_type,
                    state=subtask.state,
                    priority=subtask.priority,
                    assigned_execution_family=subtask.assigned_execution_family
                    or self._default_execution_family(subtask.task_type),
                    approval_policy=subtask.approval_policy,
                    success_mode=request.success_mode,
                    context_json=self._subtask_context(request, subtask),
                )
                self.session.add(task)
                await self.session.flush()
                key_to_task_id[subtask.key] = task.id
                task_ids.append(task.id)
                await self._link_entities(task.id, request.linked_entity_ids)

            for subtask in subtask_specs:
                for dependency_key in subtask.depends_on:
                    edge = TaskEdge(
                        workspace_id=request.workspace_id,
                        source_task_id=key_to_task_id[dependency_key],
                        target_task_id=key_to_task_id[subtask.key],
                        edge_kind="depends_on",
                        metadata_json={},
                    )
                    self.session.add(edge)
                    await self.session.flush()
                    edge_ids.append(edge.id)

        await self.session.commit()
        return RuntimeIntakeResponse(root_task_id=root_task.id, task_ids=task_ids, edge_ids=edge_ids)

    async def intake_event(
        self,
        event_id: UUID,
        *,
        state: str = "ready",
    ) -> RuntimeIntakeResponse:
        event = await self.session.get(Event, event_id)
        if event is None:
            raise ValueError(f"Event {event_id} not found")

        linked_entity_ids = (
            await self.session.execute(select(EventEntity.entity_id).where(EventEntity.event_id == event_id))
        ).scalars().all()

        request = RuntimeIntakeRequest(
            workspace_id=event.workspace_id,
            title=self._title_from_event(event),
            objective=f"Follow up on {event.source_component} {event.event_type} for {event.display_name or event.source_native_id or event.source_object_type}.",
            task_type=f"{event.source_component}.{event.source_object_type}.{event.event_type}",
            assigned_execution_family="planner",
            state=state,
            linked_event_id=event.id,
            linked_entity_ids=list(linked_entity_ids),
            context_json={
                "source_event_id": str(event.id),
                "source_component": event.source_component,
                "source_native_id": event.source_native_id,
                "display_name": event.display_name,
            },
            auto_decompose=False,
        )
        return await self.intake_request(request)

    async def maybe_auto_intake(self, event: Event) -> list[UUID]:
        if not settings.AUTO_INTAKE_ENABLED:
            return []
        if event.source_component not in {"outline", "gitlab", "clawcluster"}:
            return []

        existing_tasks = (
            await self.session.execute(select(Task).where(Task.workspace_id == event.workspace_id))
        ).scalars().all()
        source_event_id = str(event.id)
        if any((task.context_json or {}).get("source_event_id") == source_event_id for task in existing_tasks):
            return []

        response = await self.intake_event(event.id, state="draft")
        return response.task_ids

    def _outline_template_specs(self, request: RuntimeIntakeRequest) -> list[IntakeSubtaskCreate]:
        task_type = (request.task_type or "").strip()
        context = dict(request.context_json or {})
        if not task_type.startswith("outline.document."):
            if task_type == "outline.revision.read":
                return [
                    IntakeSubtaskCreate(
                        key="read_revision",
                        title="Read Outline revision",
                        objective="Fetch a specific Outline revision snapshot.",
                        task_type="outline.revision.read.execute",
                        assigned_execution_family="outline",
                        context_json={**context, "action": "revisions.info"},
                    )
                ]
            return []

        if task_type == "outline.document.read":
            return [
                IntakeSubtaskCreate(
                    key="read_document",
                    title="Read Outline document",
                    objective="Fetch the current Outline document payload.",
                    task_type="outline.document.read.execute",
                    assigned_execution_family="outline",
                    context_json={**context, "action": "documents.info"},
                )
            ]

        if task_type == "outline.document.history":
            return [
                IntakeSubtaskCreate(
                    key="list_document_revisions",
                    title="List Outline document revisions",
                    objective="Fetch the available revision history for the Outline document.",
                    task_type="outline.document.history.execute",
                    assigned_execution_family="outline",
                    context_json={**context, "action": "revisions.list"},
                )
            ]

        if task_type == "outline.document.create":
            return [
                IntakeSubtaskCreate(
                    key="create_document",
                    title="Create Outline document",
                    objective="Create the new Outline document.",
                    task_type="outline.document.create.execute",
                    assigned_execution_family="outline",
                    context_json={**context, "action": "documents.create"},
                )
            ]

        if task_type == "outline.document.restore":
            return [
                IntakeSubtaskCreate(
                    key="restore_document_revision",
                    title="Restore Outline document revision",
                    objective="Restore the Outline document to the requested revision snapshot.",
                    task_type="outline.document.restore.execute",
                    assigned_execution_family="outline",
                    context_json={**context, "action": "documents.restore"},
                )
            ]

        if task_type == "outline.document.delete":
            return [
                IntakeSubtaskCreate(
                    key="delete_document",
                    title="Delete Outline document",
                    objective="Delete the target Outline document.",
                    task_type="outline.document.delete.execute",
                    assigned_execution_family="outline",
                    context_json={**context, "action": "documents.delete"},
                )
            ]

        if task_type == "outline.document.update":
            return [
                IntakeSubtaskCreate(
                    key="fetch_current_document",
                    title="Fetch current Outline document",
                    objective="Read the current Outline document before applying updates.",
                    task_type="outline.document.read.execute",
                    assigned_execution_family="outline",
                    context_json={**context, "action": "documents.info"},
                ),
                IntakeSubtaskCreate(
                    key="write_document_update",
                    title="Write Outline document update",
                    objective="Apply the new title or text to the Outline document.",
                    task_type="outline.document.update.execute",
                    assigned_execution_family="outline",
                    context_json={**context, "action": "documents.update"},
                    depends_on=["fetch_current_document"],
                ),
            ]

        return []

    async def _link_entities(self, task_id: UUID, entity_ids: Iterable[UUID]) -> None:
        for entity_id in entity_ids:
            self.session.add(
                TaskEntity(
                    task_id=task_id,
                    entity_id=entity_id,
                    relationship="related",
                )
            )
        await self.session.flush()

    @staticmethod
    def _default_execution_family(task_type: str | None) -> str | None:
        if not task_type:
            return None
        if task_type.startswith("outline.document.") or task_type.startswith("outline.revision."):
            return "outline"
        return None

    @staticmethod
    def _title_from_event(event: Event) -> str:
        display_name = event.display_name or event.source_native_id or event.source_object_type
        return f"Follow up {event.source_component} {event.event_type}: {display_name}"

    @staticmethod
    def _root_context(request: RuntimeIntakeRequest) -> dict[str, Any]:
        context = dict(request.context_json or {})
        if request.linked_event_id:
            context.setdefault("source_event_id", str(request.linked_event_id))
        context.setdefault("intake_created_at", datetime.now(timezone.utc).isoformat())
        return context

    @staticmethod
    def _subtask_context(request: RuntimeIntakeRequest, subtask: IntakeSubtaskCreate) -> dict[str, Any]:
        merged = dict(request.context_json or {})
        merged.update(subtask.context_json or {})
        if request.linked_event_id:
            merged.setdefault("source_event_id", str(request.linked_event_id))
        return merged
