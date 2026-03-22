from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models.dispatches import Dispatch, Schedule
from ..models.tasks import Task
from ..schemas.runtime import RuntimeTickResponse
from .dispatch_executor import DispatchExecutor
from .dispatch_planner import DispatchPlanner
from .hatchet_client import HatchetClient
from .runtime_supervisor import RuntimeSupervisor


logger = logging.getLogger(__name__)

SCHEDULE_REARMABLE_TASK_STATES = {
    "draft",
    "scheduled",
    "blocked",
    "succeeded",
    "failed",
    "cancelled",
}


class RuntimeCoordinator:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.supervisor = RuntimeSupervisor(session)

    async def run_once(self, workspace_id: UUID | None = None) -> RuntimeTickResponse:
        promoted_schedule_count = await self.promote_due_schedules(workspace_id)
        planned_dispatch_count = await self.plan_dispatches(workspace_id)
        submitted_dispatch_count = await self.submit_pending_dispatches(workspace_id)
        reconciled_dispatch_count = await self.reconcile_inflight_dispatches(workspace_id)
        await self.session.commit()
        return RuntimeTickResponse(
            promoted_schedule_count=promoted_schedule_count,
            planned_dispatch_count=planned_dispatch_count,
            submitted_dispatch_count=submitted_dispatch_count,
            reconciled_dispatch_count=reconciled_dispatch_count,
        )

    async def promote_due_schedules(self, workspace_id: UUID | None = None) -> int:
        now = datetime.now(timezone.utc)
        statement = select(Schedule).where(
            Schedule.enabled.is_(True),
            Schedule.next_run_at.is_not(None),
            Schedule.next_run_at <= now,
        ).with_for_update(skip_locked=True)
        if workspace_id is not None:
            statement = statement.where(Schedule.workspace_id == workspace_id)

        schedules = (await self.session.execute(statement)).scalars().all()
        promoted_count = 0
        for schedule in schedules:
            schedule_due_at = schedule.next_run_at or now
            should_advance_schedule = schedule.task_id is None
            if schedule.task_id is not None:
                task = await self.session.get(Task, schedule.task_id)
                if task is None:
                    logger.warning(
                        "Skipping schedule promotion for missing task schedule_id=%s task_id=%s",
                        schedule.id,
                        schedule.task_id,
                    )
                    should_advance_schedule = True
                elif task.state in SCHEDULE_REARMABLE_TASK_STATES:
                    task.state = "ready"
                    task.updated_at = now
                    promoted_count += 1
                    should_advance_schedule = True
                else:
                    logger.info(
                        "Leaving due schedule pending until task becomes rearmable "
                        "schedule_id=%s task_id=%s task_state=%s next_run_at=%s",
                        schedule.id,
                        schedule.task_id,
                        task.state,
                        schedule.next_run_at,
                    )

            if not should_advance_schedule:
                continue
            schedule.last_run_at = now
            next_run_at = self._next_run_at(
                schedule,
                now,
                reference_time=schedule_due_at,
            )
            schedule.next_run_at = next_run_at
            if next_run_at is None:
                schedule.enabled = False
            schedule.updated_at = now

        await self.session.flush()
        return promoted_count

    async def plan_dispatches(self, workspace_id: UUID | None = None) -> int:
        workspace_ids = [workspace_id] if workspace_id is not None else await self._workspace_ids_with_ready_tasks()
        planned_count = 0
        for candidate_workspace_id in workspace_ids:
            planned_count += len(await DispatchPlanner(self.session).plan_dispatches(candidate_workspace_id))
        return planned_count

    async def submit_pending_dispatches(self, workspace_id: UUID | None = None) -> int:
        statement = (
            select(Dispatch)
            .where(Dispatch.state == "pending")
            .order_by(Dispatch.created_at.asc())
            .with_for_update(skip_locked=True)
        )
        if workspace_id is not None:
            statement = statement.where(Dispatch.workspace_id == workspace_id)

        dispatches = (await self.session.execute(statement)).scalars().all()
        if not dispatches:
            return 0

        submitted_count = 0
        if settings.RUNTIME_EXECUTION_MODE == "inline":
            executor = DispatchExecutor(self.session)
            for dispatch in dispatches:
                await self.supervisor.mark_dispatch_started(dispatch)
                await executor.execute(dispatch)
                submitted_count += 1
            return submitted_count

        hatchet_client = HatchetClient()
        for dispatch in dispatches:
            try:
                response_json = await hatchet_client.submit_workflow(
                    workflow_name=settings.HATCHET_RUNTIME_WORKFLOW,
                    input_data={"dispatch_id": str(dispatch.id)},
                )
            except Exception as error:
                await self.supervisor.mark_dispatch_failed(dispatch, error)
                continue

            await self.supervisor.mark_dispatch_submitted(
                dispatch,
                transport="hatchet",
                response_json=response_json,
            )
            submitted_count += 1

        return submitted_count

    async def reconcile_inflight_dispatches(self, workspace_id: UUID | None = None) -> int:
        if settings.RUNTIME_EXECUTION_MODE != "hatchet":
            return 0

        statement = select(Dispatch).where(Dispatch.state.in_(("queued", "running"))).with_for_update(skip_locked=True)
        if workspace_id is not None:
            statement = statement.where(Dispatch.workspace_id == workspace_id)

        dispatches = (await self.session.execute(statement)).scalars().all()
        if not dispatches:
            return 0

        hatchet_client = HatchetClient()
        reconciled_count = 0
        for dispatch in dispatches:
            runtime_json = dict((dispatch.payload_json or {}).get("runtime") or {})
            run_id = runtime_json.get("hatchet_run_id")
            if not run_id:
                logger.info("Skipping Hatchet reconciliation for dispatch=%s without hatchet_run_id", dispatch.id)
                continue
            try:
                response_json = await hatchet_client.get_workflow_run(run_id)
            except Exception:
                logger.exception(
                    "Failed to fetch Hatchet workflow run state for dispatch=%s run_id=%s",
                    dispatch.id,
                    run_id,
                )
                continue

            status = self._extract_hatchet_status(response_json)
            if not status:
                logger.warning(
                    "Hatchet workflow run payload did not include a recognizable status for dispatch=%s run_id=%s payload=%s",
                    dispatch.id,
                    run_id,
                    response_json,
                )
                continue
            logger.info(
                "Reconciling Hatchet workflow run dispatch=%s run_id=%s status=%s",
                dispatch.id,
                run_id,
                status,
            )
            if await self.supervisor.apply_hatchet_status(dispatch, str(status), response_json):
                reconciled_count += 1

        return reconciled_count

    async def _workspace_ids_with_ready_tasks(self) -> list[UUID]:
        result = await self.session.execute(
            select(Task.workspace_id).where(Task.state == "ready").distinct().order_by(Task.workspace_id.asc())
        )
        return list(result.scalars().all())

    @staticmethod
    def _next_run_at(
        schedule: Schedule,
        now: datetime,
        *,
        reference_time: datetime | None = None,
    ) -> datetime | None:
        config_json = dict(schedule.config_json or {})
        anchor = reference_time or now
        interval_seconds = config_json.get("interval_seconds")
        if isinstance(interval_seconds, (int, float)) and interval_seconds > 0:
            return now + timedelta(seconds=float(interval_seconds))

        alias = (schedule.cron_expression or "").strip().lower()
        if alias == "@hourly":
            return RuntimeCoordinator._advance_recurring_time(
                reference_time=anchor,
                now=now,
                step=timedelta(hours=1),
            )
        if alias == "@daily":
            return RuntimeCoordinator._advance_recurring_time(
                reference_time=anchor,
                now=now,
                step=timedelta(days=1),
            )
        if alias == "@weekly":
            return RuntimeCoordinator._advance_recurring_time(
                reference_time=anchor,
                now=now,
                step=timedelta(weeks=1),
            )

        return None

    @staticmethod
    def _advance_recurring_time(
        *,
        reference_time: datetime,
        now: datetime,
        step: timedelta,
    ) -> datetime:
        step_seconds = step.total_seconds()
        elapsed_seconds = max((now - reference_time).total_seconds(), 0.0)
        increments = int(elapsed_seconds // step_seconds) + 1
        return reference_time + (step * increments)

    @staticmethod
    def _extract_hatchet_status(response_json: dict[str, Any] | None) -> str | None:
        if not isinstance(response_json, dict):
            return None

        details_json = response_json.get("details")
        nested_details = details_json if isinstance(details_json, dict) else {}
        nested_run = nested_details.get("run")
        nested_run_json = nested_run if isinstance(nested_run, dict) else {}

        candidates = (
            response_json.get("status"),
            nested_run_json.get("status"),
            nested_details.get("status"),
            response_json.get("run", {}).get("status") if isinstance(response_json.get("run"), dict) else None,
        )
        for candidate in candidates:
            if candidate:
                return str(candidate)
        return None
