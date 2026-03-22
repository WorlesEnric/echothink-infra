import logging
from uuid import uuid4

import pytest

from app.models.tasks import Task
from app.services.dispatch_executor import DispatchExecutor
from tests.fixtures.factories import create_dispatch, create_task


logger = logging.getLogger("tests.dispatch_executor")
pytestmark = [pytest.mark.component, pytest.mark.infra]


@pytest.mark.clawcluster
@pytest.mark.asyncio
async def test_dispatch_executor_records_acknowledged_attempt(monkeypatch, db_session) -> None:
    workspace_id = uuid4()
    logger.info("Preparing pending clawcluster dispatch")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Update outline",
        state="ready",
    )
    dispatch = await create_dispatch(
        db_session,
        task_id=task.id,
        workspace_id=workspace_id,
        target="clawcluster",
        execution_family="agent",
        payload_json={"document_id": "doc-123"},
    )
    await db_session.commit()

    async def fake_dispatch_to_clawcluster(self, outbound_dispatch):
        assert outbound_dispatch.id == dispatch.id
        return {"run_id": "run-123", "status": "accepted"}

    monkeypatch.setattr(
        DispatchExecutor,
        "_dispatch_to_clawcluster",
        fake_dispatch_to_clawcluster,
    )
    logger.info("Executing dispatch and expecting acknowledged attempt")

    attempt = await DispatchExecutor(db_session).execute(dispatch)
    persisted_task = await db_session.get(Task, task.id)

    logger.info(
        "Attempt status=%s response=%s dispatch_state=%s task_state=%s",
        attempt.status,
        attempt.response_json,
        dispatch.state,
        persisted_task.state if persisted_task is not None else None,
    )
    assert attempt.attempt_number == 1
    assert attempt.status == "acknowledged"
    assert attempt.response_json == {"run_id": "run-123", "status": "accepted"}
    assert attempt.error_message is None
    assert attempt.completed_at is not None
    assert dispatch.state == "running"
    assert persisted_task is not None
    assert persisted_task.state == "running"


@pytest.mark.asyncio
async def test_dispatch_executor_records_failed_attempt(monkeypatch, db_session) -> None:
    workspace_id = uuid4()
    logger.info("Preparing pending hatchet dispatch that will fail")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Run durable workflow",
        state="ready",
    )
    dispatch = await create_dispatch(
        db_session,
        task_id=task.id,
        workspace_id=workspace_id,
        target="hatchet",
        execution_family="workflow",
        payload_json={"workflow_name": "taskcenter-dispatch"},
    )
    await db_session.commit()

    async def fake_dispatch_to_hatchet(self, _dispatch):
        raise RuntimeError("hatchet unavailable")

    monkeypatch.setattr(DispatchExecutor, "_dispatch_to_hatchet", fake_dispatch_to_hatchet)
    logger.info("Executing dispatch and expecting failure path")

    attempt = await DispatchExecutor(db_session).execute(dispatch)

    logger.info("Attempt status=%s error=%s", attempt.status, attempt.error_message)
    assert attempt.attempt_number == 1
    assert attempt.status == "failed"
    assert attempt.error_message == "hatchet unavailable"
    assert dispatch.state == "failed"
