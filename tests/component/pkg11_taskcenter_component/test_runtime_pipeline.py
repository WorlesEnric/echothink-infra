import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.config import settings
from app.models.dispatches import Dispatch
from app.models.tasks import Task, TaskEdge, TaskEntity
from app.services.hatchet_client import HatchetClient
from app.services.outline_executor import OutlineExecutor
from app.services.runtime_coordinator import RuntimeCoordinator
from tests.fixtures.factories import (
    create_dispatch,
    create_entity,
    create_event,
    create_event_entity,
    create_schedule,
    create_task,
)


logger = logging.getLogger("tests.runtime_pipeline")
pytestmark = [pytest.mark.component, pytest.mark.infra]


@pytest.mark.asyncio
async def test_runtime_intake_and_two_ticks_execute_outline_update_graph(
    async_client,
    db_session,
    monkeypatch,
) -> None:
    workspace_id = uuid4()
    linked_entity = await create_entity(
        db_session,
        workspace_id=workspace_id,
        ontology_type="document",
        canonical_name="Runtime Spec",
    )
    await db_session.commit()

    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "inline")
    outline_calls: list[str] = []

    async def fake_execute(self, action: str, payload: dict) -> dict:
        logger.info(
            "Direct Outline executor invoked action=%s document_id=%s title=%s",
            action,
            payload.get("document_id"),
            payload.get("title"),
        )
        outline_calls.append(action)
        document_id = payload.get("document_id", "doc-generated")
        return {
            "status": "completed",
            "action": action,
            "document_id": document_id,
            "outline_response": {"data": {"id": document_id}},
        }

    monkeypatch.setattr(OutlineExecutor, "execute", fake_execute)

    logger.info("Posting runtime intake request for an auto-decomposed Outline update task")
    intake_response = await async_client.post(
        "/api/v1/runtime/intake",
        json={
            "workspace_id": str(workspace_id),
            "title": "Refresh local Outline runtime notes",
            "objective": "Update the local Outline document with the newest runtime pipeline behavior.",
            "task_type": "outline.document.update",
            "linked_entity_ids": [str(linked_entity.id)],
            "context_json": {
                "document_id": "doc-123",
                "title": "Runtime Notes",
                "text": "Runtime pipeline updated",
            },
        },
    )

    assert intake_response.status_code == 201
    intake_json = intake_response.json()
    root_task_id = UUID(intake_json["root_task_id"])
    created_task_ids = [UUID(task_id) for task_id in intake_json["task_ids"]]
    assert len(created_task_ids) == 3
    assert len(intake_json["edge_ids"]) == 1

    tasks = {task_id: await db_session.get(Task, task_id) for task_id in created_task_ids}
    task_edges = (
        await db_session.execute(select(TaskEdge).where(TaskEdge.workspace_id == workspace_id))
    ).scalars().all()
    task_entities = (
        await db_session.execute(select(TaskEntity).where(TaskEntity.entity_id == linked_entity.id))
    ).scalars().all()

    logger.info(
        "Created root_task_id=%s total_tasks=%s total_edges=%s linked_task_entities=%s",
        root_task_id,
        len(created_task_ids),
        len(task_edges),
        len(task_entities),
    )
    assert tasks[root_task_id] is not None
    assert tasks[root_task_id].state == "running"
    assert len(task_edges) == 1
    assert len(task_entities) == 3

    logger.info("Running first runtime tick; only the read subtask should execute")
    first_tick_response = await async_client.post(
        "/api/v1/runtime/tick",
        params={"workspace_id": str(workspace_id)},
    )
    assert first_tick_response.status_code == 200
    assert first_tick_response.json() == {
        "promoted_schedule_count": 0,
        "planned_dispatch_count": 1,
        "submitted_dispatch_count": 1,
        "reconciled_dispatch_count": 0,
    }

    for task in tasks.values():
        await db_session.refresh(task)

    first_dispatches = (
        await db_session.execute(
            select(Dispatch).where(Dispatch.workspace_id == workspace_id).order_by(Dispatch.created_at.asc())
        )
    ).scalars().all()
    read_task = next(task for task in tasks.values() if task and task.task_type == "outline.document.read.execute")
    write_task = next(task for task in tasks.values() if task and task.task_type == "outline.document.update.execute")

    logger.info(
        "After first tick root_state=%s read_state=%s write_state=%s dispatches=%s outline_calls=%s",
        tasks[root_task_id].state if tasks[root_task_id] else None,
        read_task.state,
        write_task.state,
        len(first_dispatches),
        outline_calls,
    )
    assert outline_calls == ["documents.info"]
    assert len(first_dispatches) == 1
    assert first_dispatches[0].state == "succeeded"
    assert read_task.state == "succeeded"
    assert write_task.state == "ready"
    assert tasks[root_task_id].state == "blocked"

    logger.info("Running second runtime tick; the write subtask should now execute and close the parent")
    second_tick_response = await async_client.post(
        "/api/v1/runtime/tick",
        params={"workspace_id": str(workspace_id)},
    )
    assert second_tick_response.status_code == 200
    assert second_tick_response.json() == {
        "promoted_schedule_count": 0,
        "planned_dispatch_count": 1,
        "submitted_dispatch_count": 1,
        "reconciled_dispatch_count": 0,
    }

    for task in tasks.values():
        await db_session.refresh(task)

    second_dispatches = (
        await db_session.execute(
            select(Dispatch).where(Dispatch.workspace_id == workspace_id).order_by(Dispatch.created_at.asc())
        )
    ).scalars().all()

    logger.info(
        "After second tick root_state=%s read_state=%s write_state=%s dispatches=%s outline_calls=%s",
        tasks[root_task_id].state if tasks[root_task_id] else None,
        read_task.state,
        write_task.state,
        len(second_dispatches),
        outline_calls,
    )
    assert outline_calls == ["documents.info", "documents.update"]
    assert len(second_dispatches) == 2
    assert all(dispatch.state == "succeeded" for dispatch in second_dispatches)
    assert read_task.state == "succeeded"
    assert write_task.state == "succeeded"
    assert tasks[root_task_id].state == "succeeded"


@pytest.mark.asyncio
async def test_runtime_tick_executes_outline_revision_history_lookup(async_client, db_session, monkeypatch) -> None:
    workspace_id = uuid4()
    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "inline")

    outline_calls: list[tuple[str, dict]] = []

    async def fake_execute(self, action: str, payload: dict) -> dict:
        logger.info("Revision history lookup action=%s payload=%s", action, payload)
        outline_calls.append((action, dict(payload)))
        return {
            "status": "completed",
            "action": action,
            "document_id": payload.get("document_id"),
            "revision_count": 3,
            "revision_ids": ["rev-1", "rev-2", "rev-3"],
            "outline_response": {"data": [{"id": "rev-1"}, {"id": "rev-2"}, {"id": "rev-3"}]},
        }

    monkeypatch.setattr(OutlineExecutor, "execute", fake_execute)

    logger.info("Posting runtime intake request for Outline revision history lookup")
    intake_response = await async_client.post(
        "/api/v1/runtime/intake",
        json={
            "workspace_id": str(workspace_id),
            "title": "Inspect local Outline revision history",
            "task_type": "outline.document.history",
            "context_json": {"document_id": "doc-123"},
        },
    )
    assert intake_response.status_code == 201

    task_ids = [UUID(task_id) for task_id in intake_response.json()["task_ids"]]
    root_task = await db_session.get(Task, task_ids[0])
    child_task = await db_session.get(Task, task_ids[1])
    assert root_task is not None
    assert child_task is not None
    assert child_task.task_type == "outline.document.history.execute"
    assert child_task.context_json["action"] == "revisions.list"

    logger.info("Running runtime tick to execute the revision history lookup")
    tick_response = await async_client.post(
        "/api/v1/runtime/tick",
        params={"workspace_id": str(workspace_id)},
    )
    assert tick_response.status_code == 200

    await db_session.refresh(root_task)
    await db_session.refresh(child_task)
    dispatch = (
        await db_session.execute(select(Dispatch).where(Dispatch.task_id == child_task.id))
    ).scalar_one()

    logger.info(
        "History lookup finished root_state=%s child_state=%s dispatch_state=%s calls=%s",
        root_task.state,
        child_task.state,
        dispatch.state,
        outline_calls,
    )
    assert outline_calls == [("revisions.list", {"document_id": "doc-123", "action": "revisions.list"})]
    assert dispatch.state == "succeeded"
    assert child_task.state == "succeeded"
    assert root_task.state == "succeeded"


@pytest.mark.asyncio
async def test_runtime_tick_executes_outline_restore_from_revision(async_client, db_session, monkeypatch) -> None:
    workspace_id = uuid4()
    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "inline")

    outline_calls: list[tuple[str, dict]] = []

    async def fake_execute(self, action: str, payload: dict) -> dict:
        logger.info("Revision restore action=%s payload=%s", action, payload)
        outline_calls.append((action, dict(payload)))
        return {
            "status": "completed",
            "action": action,
            "document_id": payload.get("document_id"),
            "revision_id": payload.get("revision_id"),
            "outline_response": {"data": {"id": payload.get("document_id")}},
        }

    monkeypatch.setattr(OutlineExecutor, "execute", fake_execute)

    logger.info("Posting runtime intake request for Outline revision restore")
    intake_response = await async_client.post(
        "/api/v1/runtime/intake",
        json={
            "workspace_id": str(workspace_id),
            "title": "Rollback local Outline document",
            "task_type": "outline.document.restore",
            "context_json": {"document_id": "doc-123", "revision_id": "rev-2"},
        },
    )
    assert intake_response.status_code == 201

    task_ids = [UUID(task_id) for task_id in intake_response.json()["task_ids"]]
    root_task = await db_session.get(Task, task_ids[0])
    child_task = await db_session.get(Task, task_ids[1])
    assert root_task is not None
    assert child_task is not None
    assert child_task.task_type == "outline.document.restore.execute"
    assert child_task.context_json["action"] == "documents.restore"

    logger.info("Running runtime tick to execute the revision restore")
    tick_response = await async_client.post(
        "/api/v1/runtime/tick",
        params={"workspace_id": str(workspace_id)},
    )
    assert tick_response.status_code == 200

    await db_session.refresh(root_task)
    await db_session.refresh(child_task)
    dispatch = (
        await db_session.execute(select(Dispatch).where(Dispatch.task_id == child_task.id))
    ).scalar_one()

    logger.info(
        "Revision restore finished root_state=%s child_state=%s dispatch_state=%s calls=%s",
        root_task.state,
        child_task.state,
        dispatch.state,
        outline_calls,
    )
    assert outline_calls == [("documents.restore", {"document_id": "doc-123", "revision_id": "rev-2", "action": "documents.restore"})]
    assert dispatch.state == "succeeded"
    assert child_task.state == "succeeded"
    assert root_task.state == "succeeded"


@pytest.mark.asyncio
async def test_runtime_tick_promotes_due_manual_schedule_into_human_queue(db_session, monkeypatch) -> None:
    workspace_id = uuid4()
    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "inline")

    logger.info("Creating a scheduled manual-review task that is already due")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Review generated Outline update",
        state="scheduled",
        approval_policy="manual",
    )
    schedule = await create_schedule(
        db_session,
        workspace_id=workspace_id,
        task_id=task.id,
        schedule_type="interval",
        next_run_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        config_json={"interval_seconds": 900},
    )
    await db_session.commit()

    logger.info("Running runtime coordinator once to promote the schedule and queue the human review")
    tick_result = await RuntimeCoordinator(db_session).run_once(workspace_id=workspace_id)
    await db_session.refresh(task)
    await db_session.refresh(schedule)

    dispatch = (
        await db_session.execute(select(Dispatch).where(Dispatch.task_id == task.id))
    ).scalar_one()
    logger.info(
        "Schedule processed promoted=%s task_state=%s dispatch_target=%s dispatch_state=%s next_run_at=%s",
        tick_result.promoted_schedule_count,
        task.state,
        dispatch.target,
        dispatch.state,
        schedule.next_run_at,
    )

    assert tick_result.promoted_schedule_count == 1
    assert tick_result.planned_dispatch_count == 1
    assert tick_result.submitted_dispatch_count == 1
    assert tick_result.reconciled_dispatch_count == 0
    assert task.state == "awaiting_human"
    assert dispatch.target == "human"
    assert dispatch.state == "awaiting_human"
    assert schedule.last_run_at is not None
    assert schedule.next_run_at is not None
    assert schedule.next_run_at > schedule.last_run_at
    assert schedule.enabled is True


@pytest.mark.asyncio
async def test_runtime_tick_rearms_terminal_interval_task_and_queues_next_dispatch(
    db_session,
    monkeypatch,
) -> None:
    workspace_id = uuid4()
    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "inline")

    logger.info("Creating an already-succeeded manual task that should be re-armed by a due interval schedule")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Repeat manual review",
        state="succeeded",
        approval_policy="manual",
    )
    schedule = await create_schedule(
        db_session,
        workspace_id=workspace_id,
        task_id=task.id,
        schedule_type="interval",
        next_run_at=datetime.now(timezone.utc) - timedelta(minutes=2),
        config_json={"interval_seconds": 120},
    )
    await db_session.commit()

    tick_result = await RuntimeCoordinator(db_session).run_once(workspace_id=workspace_id)
    await db_session.refresh(task)
    await db_session.refresh(schedule)

    dispatch = (
        await db_session.execute(select(Dispatch).where(Dispatch.task_id == task.id))
    ).scalar_one()
    logger.info(
        "Terminal task rearm processed promoted=%s task_state=%s dispatch_state=%s next_run_at=%s",
        tick_result.promoted_schedule_count,
        task.state,
        dispatch.state,
        schedule.next_run_at,
    )

    assert tick_result.promoted_schedule_count == 1
    assert tick_result.planned_dispatch_count == 1
    assert tick_result.submitted_dispatch_count == 1
    assert task.state == "awaiting_human"
    assert dispatch.state == "awaiting_human"
    assert schedule.last_run_at is not None
    assert schedule.next_run_at is not None
    assert schedule.next_run_at > schedule.last_run_at
    assert schedule.enabled is True


@pytest.mark.asyncio
async def test_runtime_tick_interval_schedule_rearms_from_actual_execution_time_not_stale_due_time(
    db_session,
    monkeypatch,
) -> None:
    workspace_id = uuid4()
    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "inline")

    logger.info("Creating a slightly overdue interval schedule that should not compress the next run window")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Interval cadence anchor",
        state="succeeded",
        approval_policy="manual",
    )
    schedule = await create_schedule(
        db_session,
        workspace_id=workspace_id,
        task_id=task.id,
        schedule_type="interval",
        next_run_at=datetime.now(timezone.utc) - timedelta(seconds=30),
        config_json={"interval_seconds": 120},
    )
    await db_session.commit()

    tick_result = await RuntimeCoordinator(db_session).run_once(workspace_id=workspace_id)
    await db_session.refresh(schedule)

    assert tick_result.promoted_schedule_count == 1
    assert schedule.last_run_at is not None
    assert schedule.next_run_at is not None

    interval_gap = (schedule.next_run_at - schedule.last_run_at).total_seconds()
    logger.info(
        "Interval schedule rearmed from actual execution time schedule_id=%s last_run_at=%s next_run_at=%s gap_seconds=%s",
        schedule.id,
        schedule.last_run_at,
        schedule.next_run_at,
        interval_gap,
    )

    assert 118.0 <= interval_gap <= 122.0


@pytest.mark.asyncio
async def test_runtime_tick_keeps_due_interval_schedule_pending_while_task_is_running(
    db_session,
    monkeypatch,
) -> None:
    workspace_id = uuid4()
    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "inline")

    logger.info("Creating a running task with a due interval schedule that must not burst another dispatch")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Long running repeated task",
        state="running",
    )
    original_due_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    schedule = await create_schedule(
        db_session,
        workspace_id=workspace_id,
        task_id=task.id,
        schedule_type="interval",
        next_run_at=original_due_at,
        config_json={"interval_seconds": 60},
    )
    await db_session.commit()

    tick_result = await RuntimeCoordinator(db_session).run_once(workspace_id=workspace_id)
    await db_session.refresh(task)
    await db_session.refresh(schedule)

    dispatches = (
        await db_session.execute(select(Dispatch).where(Dispatch.task_id == task.id))
    ).scalars().all()
    logger.info(
        "Running task schedule dedupe processed promoted=%s task_state=%s dispatch_count=%s next_run_at=%s",
        tick_result.promoted_schedule_count,
        task.state,
        len(dispatches),
        schedule.next_run_at,
    )

    assert tick_result.promoted_schedule_count == 0
    assert tick_result.planned_dispatch_count == 0
    assert tick_result.submitted_dispatch_count == 0
    assert task.state == "running"
    assert dispatches == []
    assert schedule.last_run_at is None
    assert schedule.next_run_at == original_due_at
    assert schedule.enabled is True


@pytest.mark.clawcluster
@pytest.mark.asyncio
async def test_runtime_coordinator_submits_pending_dispatch_to_hatchet(db_session, monkeypatch) -> None:
    workspace_id = uuid4()
    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "hatchet")

    logger.info("Creating a pending clawcluster dispatch that should be transported through Hatchet")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Delegate agent work through runtime worker",
        state="dispatched",
    )
    dispatch = await create_dispatch(
        db_session,
        task_id=task.id,
        workspace_id=workspace_id,
        target="clawcluster",
        execution_family="agent",
        payload_json={"context": {"document_id": "doc-transport"}},
        state="pending",
    )
    await db_session.commit()

    async def fake_submit_workflow(self, workflow_name: str, input_data: dict) -> dict:
        logger.info("Hatchet submit called workflow=%s input=%s", workflow_name, input_data)
        assert workflow_name == settings.HATCHET_RUNTIME_WORKFLOW
        assert input_data == {"dispatch_id": str(dispatch.id)}
        return {"workflow_run_id": "run-456", "status": "QUEUED"}

    monkeypatch.setattr(HatchetClient, "submit_workflow", fake_submit_workflow)

    submitted_count = await RuntimeCoordinator(db_session).submit_pending_dispatches(workspace_id=workspace_id)
    await db_session.refresh(dispatch)
    await db_session.refresh(task)

    logger.info(
        "After Hatchet submit submitted_count=%s dispatch_state=%s runtime=%s task_state=%s",
        submitted_count,
        dispatch.state,
        dispatch.payload_json.get("runtime"),
        task.state,
    )
    assert submitted_count == 1
    assert dispatch.state == "queued"
    assert dispatch.target == "clawcluster"
    assert dispatch.payload_json["runtime"]["transport"] == "hatchet"
    assert dispatch.payload_json["runtime"]["hatchet_run_id"] == "run-456"
    assert dispatch.payload_json["runtime"]["submit_response"] == {
        "workflow_run_id": "run-456",
        "status": "QUEUED",
    }
    assert task.state == "dispatched"


@pytest.mark.clawcluster
@pytest.mark.asyncio
async def test_runtime_coordinator_reconciles_failed_hatchet_run(db_session, monkeypatch) -> None:
    workspace_id = uuid4()
    monkeypatch.setattr(settings, "RUNTIME_EXECUTION_MODE", "hatchet")

    logger.info("Creating a queued dispatch with an existing Hatchet run id")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Observe runtime worker completion",
        state="running",
    )
    dispatch = await create_dispatch(
        db_session,
        task_id=task.id,
        workspace_id=workspace_id,
        target="clawcluster",
        execution_family="agent",
        payload_json={"runtime": {"hatchet_run_id": "run-999"}},
        state="queued",
    )
    await db_session.commit()

    async def fake_get_workflow_run(self, run_id: str) -> dict:
        logger.info("Hatchet status lookup called run_id=%s", run_id)
        assert run_id == "run-999"
        return {"id": run_id, "status": "FAILED", "error": "agent crashed"}

    monkeypatch.setattr(HatchetClient, "get_workflow_run", fake_get_workflow_run)

    reconciled_count = await RuntimeCoordinator(db_session).reconcile_inflight_dispatches(workspace_id=workspace_id)
    await db_session.refresh(dispatch)
    await db_session.refresh(task)

    logger.info(
        "After Hatchet reconciliation reconciled=%s dispatch_state=%s task_state=%s",
        reconciled_count,
        dispatch.state,
        task.state,
    )
    assert reconciled_count == 1
    assert dispatch.state == "failed"
    assert task.state == "failed"


@pytest.mark.asyncio
async def test_runtime_event_intake_endpoint_links_existing_entity(async_client, db_session) -> None:
    workspace_id = uuid4()

    logger.info("Creating an existing entity-backed event for explicit runtime intake")
    entity = await create_entity(
        db_session,
        workspace_id=workspace_id,
        ontology_type="document",
        canonical_name="Integration Notes",
    )
    event = await create_event(
        db_session,
        workspace_id=workspace_id,
        source_component="outline",
        source_object_type="document",
        event_type="updated",
        source_native_id="doc-event-123",
        display_name="Integration Notes",
        payload_json={"field": "text"},
    )
    await create_event_entity(db_session, event_id=event.id, entity_id=entity.id)
    await db_session.commit()

    response = await async_client.post(f"/api/v1/runtime/intake/events/{event.id}")
    assert response.status_code == 201
    created_task_ids = [UUID(task_id) for task_id in response.json()["created_task_ids"]]
    assert len(created_task_ids) == 1

    created_task = await db_session.get(Task, created_task_ids[0])
    linked_entities = (
        await db_session.execute(select(TaskEntity).where(TaskEntity.task_id == created_task_ids[0]))
    ).scalars().all()

    logger.info(
        "Explicit event intake created task_id=%s title=%s task_type=%s linked_entities=%s",
        created_task.id if created_task is not None else None,
        created_task.title if created_task is not None else None,
        created_task.task_type if created_task is not None else None,
        len(linked_entities),
    )
    assert created_task is not None
    assert created_task.title == "Follow up outline updated: Integration Notes"
    assert created_task.state == "ready"
    assert created_task.assigned_execution_family == "planner"
    assert created_task.task_type == "outline.document.updated"
    assert created_task.context_json["source_event_id"] == str(event.id)
    assert created_task.context_json["source_component"] == "outline"
    assert {task_entity.entity_id for task_entity in linked_entities} == {entity.id}
