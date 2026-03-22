from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.dispatches import Dispatch
from ..models.tasks import Task, TaskEdge
from .dispatch_payload_builder import DispatchPayloadBuilder


class DispatchPlanner:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def find_runnable_nodes(self, workspace_id: UUID) -> list[Task]:
        """Find ready tasks whose depends_on dependencies are all succeeded."""
        ready_tasks_result = await self.session.execute(
            select(Task)
            .where(Task.workspace_id == workspace_id, Task.state == "ready")
            .order_by(Task.priority.desc(), Task.created_at.asc())
            .with_for_update(skip_locked=True)
        )
        ready_tasks = list(ready_tasks_result.scalars().all())
        if not ready_tasks:
            return []

        dependency_states_result = await self.session.execute(
            select(TaskEdge.target_task_id, Task.state)
            .join(Task, Task.id == TaskEdge.source_task_id)
            .where(
                TaskEdge.workspace_id == workspace_id,
                TaskEdge.edge_kind == "depends_on",
                TaskEdge.target_task_id.in_([task.id for task in ready_tasks]),
            )
        )

        dependency_states: dict[UUID, list[str]] = defaultdict(list)
        for target_task_id, dependency_state in dependency_states_result.all():
            dependency_states[target_task_id].append(dependency_state)

        return [
            task
            for task in ready_tasks
            if all(state == "succeeded" for state in dependency_states.get(task.id, []))
        ]

    async def plan_dispatches(self, workspace_id: UUID) -> list[Dispatch]:
        """Find runnable tasks, create dispatch records, and mark tasks dispatched."""
        runnable_tasks = await self.find_runnable_nodes(workspace_id)
        if not runnable_tasks:
            return []

        now = datetime.now(timezone.utc)
        dispatches: list[Dispatch] = []
        payload_builder = DispatchPayloadBuilder(self.session)

        for task in runnable_tasks:
            dispatch = Dispatch(
                task_id=task.id,
                workspace_id=workspace_id,
                target=self._resolve_target(task.assigned_execution_family, task.approval_policy),
                execution_family=task.assigned_execution_family,
                payload_json=await payload_builder.build(task),
            )
            self.session.add(dispatch)
            dispatches.append(dispatch)

            task.state = "dispatched"
            task.updated_at = now

        await self.session.flush()
        await self.session.commit()

        return dispatches

    @staticmethod
    def _resolve_target(assigned_execution_family: str | None, approval_policy: str | None) -> str:
        if approval_policy == "manual":
            return "human"

        if assigned_execution_family == "workflow":
            return "n8n"

        if assigned_execution_family in {"outline", "outline_api", "durable"}:
            return "hatchet"

        return "clawcluster"
