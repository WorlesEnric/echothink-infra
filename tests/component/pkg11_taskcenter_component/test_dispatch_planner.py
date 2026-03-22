import logging
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.dispatches import Dispatch
from app.models.tasks import Task
from app.services.dispatch_planner import DispatchPlanner
from tests.fixtures.factories import create_alias, create_entity, create_task, create_task_edge, create_task_entity


logger = logging.getLogger("tests.dispatch_planner")
pytestmark = [pytest.mark.component, pytest.mark.infra]


@pytest.mark.clawcluster
@pytest.mark.asyncio
async def test_dispatch_planner_creates_dispatches_only_for_runnable_tasks(db_session) -> None:
    workspace_id = uuid4()
    logger.info("Creating dependency graph with runnable, blocked, workflow, and manual tasks")
    document_entity = await create_entity(
        db_session,
        workspace_id=workspace_id,
        ontology_type="document",
        canonical_name="Architecture Notes",
    )
    await create_alias(
        db_session,
        entity_id=document_entity.id,
        alias_value="architecture-notes",
        alias_type="slug",
        source_component="outline",
    )

    succeeded_dependency = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Prepare source content",
        state="succeeded",
    )
    runnable_task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Update outline",
        state="ready",
        priority=50,
        objective="Apply the latest architecture updates to the local Outline document.",
        context_json={"document_id": "doc-123"},
    )
    await create_task_entity(
        db_session,
        task_id=runnable_task.id,
        entity_id=document_entity.id,
        relationship="writes_to",
    )
    failed_dependency = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Broken prerequisite",
        state="failed",
    )
    blocked_task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Should stay blocked",
        state="ready",
        priority=100,
    )
    workflow_task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Kick off downstream workflow",
        state="ready",
        assigned_execution_family="workflow",
    )
    outline_task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Write Outline document update directly",
        state="ready",
        task_type="outline.document.update.execute",
        assigned_execution_family="outline",
        context_json={"document_id": "doc-456", "action": "documents.update", "title": "Runtime update"},
    )
    manual_task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Escalate for human approval",
        state="ready",
        approval_policy="manual",
    )

    await create_task_edge(
        db_session,
        workspace_id=workspace_id,
        source_task_id=succeeded_dependency.id,
        target_task_id=runnable_task.id,
    )
    await create_task_edge(
        db_session,
        workspace_id=workspace_id,
        source_task_id=failed_dependency.id,
        target_task_id=blocked_task.id,
    )
    await db_session.commit()

    logger.info("Running DispatchPlanner.plan_dispatches for workspace_id=%s", workspace_id)
    dispatches = await DispatchPlanner(db_session).plan_dispatches(workspace_id)
    logger.info(
        "Planner emitted dispatches for task_ids=%s",
        [str(dispatch.task_id) for dispatch in dispatches],
    )

    assert {dispatch.task_id for dispatch in dispatches} == {
        runnable_task.id,
        workflow_task.id,
        outline_task.id,
        manual_task.id,
    }

    dispatches_by_task = {dispatch.task_id: dispatch for dispatch in dispatches}
    assert dispatches_by_task[runnable_task.id].target == "clawcluster"
    assert dispatches_by_task[runnable_task.id].payload_json["title"] == "Update outline"
    assert dispatches_by_task[runnable_task.id].payload_json["summary"] == (
        "Apply the latest architecture updates to the local Outline document."
    )
    assert dispatches_by_task[runnable_task.id].payload_json["context"] == {"document_id": "doc-123"}
    assert dispatches_by_task[runnable_task.id].payload_json["linked_entities"] == [
        {
            "entity_id": str(document_entity.id),
            "relationship": "writes_to",
            "ontology_type": "document",
            "canonical_name": "Architecture Notes",
            "canonical_summary": None,
            "aliases": ["architecture-notes"],
            "metadata_json": {},
        }
    ]
    assert dispatches_by_task[workflow_task.id].target == "n8n"
    assert dispatches_by_task[outline_task.id].target == "hatchet"
    assert dispatches_by_task[outline_task.id].payload_json["context"]["action"] == "documents.update"
    assert dispatches_by_task[manual_task.id].target == "human"

    task_states = {
        task.id: task.state
        for task in (await db_session.execute(select(Task).where(Task.workspace_id == workspace_id))).scalars().all()
    }
    assert task_states[runnable_task.id] == "dispatched"
    assert task_states[workflow_task.id] == "dispatched"
    assert task_states[outline_task.id] == "dispatched"
    assert task_states[manual_task.id] == "dispatched"
    assert task_states[blocked_task.id] == "ready"

    stored_dispatches = (
        await db_session.execute(select(Dispatch).where(Dispatch.workspace_id == workspace_id))
    ).scalars().all()
    logger.info("Stored dispatch count=%s task_states=%s", len(stored_dispatches), task_states)
    assert len(stored_dispatches) == 4
