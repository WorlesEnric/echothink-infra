import logging
import time
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.hatchet_reconcile_live_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def _runtime_tick(taskcenter_live_runtime, *, workspace_id: str) -> dict:
    response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/runtime/tick?workspace_id={workspace_id}",
    )
    assert response.status_code == 200
    payload = response.json()
    logger.info("Runtime reconcile tick workspace_id=%s payload=%s", workspace_id, payload)
    return payload


def _create_reconcilable_dispatch(taskcenter_live_runtime, *, workspace_id: str, title: str, run_id: str) -> tuple[str, str]:
    task_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/tasks/",
        json_body={
            "workspace_id": workspace_id,
            "title": title,
            "task_type": "hatchet.runtime.probe",
            "state": "dispatched",
            "assigned_execution_family": "durable",
        },
    )
    assert task_response.status_code == 201
    task_id = task_response.json()["id"]

    dispatch_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/dispatches/",
        json_body={
            "task_id": task_id,
            "workspace_id": workspace_id,
            "target": "hatchet",
            "execution_family": "durable",
            "state": "queued",
            "payload_json": {"runtime": {"hatchet_run_id": run_id}},
        },
    )
    assert dispatch_response.status_code == 201
    dispatch_id = dispatch_response.json()["id"]
    logger.info(
        "Created reconcilable Hatchet dispatch workspace_id=%s task_id=%s dispatch_id=%s run_id=%s",
        workspace_id,
        task_id,
        dispatch_id,
        run_id,
    )
    return task_id, dispatch_id


def _wait_for_dispatch_state(
    taskcenter_live_runtime,
    dispatch_id: str,
    *,
    expected_state: str,
    workspace_id: str,
    timeout_seconds: float = 60.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload = {}
    while time.time() < deadline:
        response = taskcenter_live_runtime.request("GET", f"/api/v1/dispatches/{dispatch_id}")
        assert response.status_code == 200
        latest_payload = response.json()
        current_state = latest_payload["dispatch"]["state"]
        logger.info("Dispatch state poll dispatch_id=%s current_state=%s", dispatch_id, current_state)
        if current_state == expected_state:
            return latest_payload
        _runtime_tick(taskcenter_live_runtime, workspace_id=workspace_id)
        time.sleep(1)
    raise AssertionError(f"Dispatch {dispatch_id} did not reach state={expected_state}; latest={latest_payload}")


def _task_state(taskcenter_live_runtime, task_id: str) -> str:
    response = taskcenter_live_runtime.request("GET", f"/api/v1/tasks/{task_id}")
    assert response.status_code == 200
    return response.json()["task"]["state"]


def test_taskcenter_live_runtime_reconciles_hatchet_running_completed_failed_and_cancelled_statuses(
    taskcenter_live_runtime,
    hatchet_status_worker_runtime,
) -> None:
    running_marker = uuid4().hex[:10]
    running_run_id = hatchet_status_worker_runtime.trigger_running(marker=running_marker)
    running_workspace_id = str(uuid4())
    running_task_id, running_dispatch_id = _create_reconcilable_dispatch(
        taskcenter_live_runtime,
        workspace_id=running_workspace_id,
        title="Reconcile running Hatchet workflow",
        run_id=running_run_id,
    )

    _runtime_tick(taskcenter_live_runtime, workspace_id=running_workspace_id)
    running_dispatch_payload = _wait_for_dispatch_state(
        taskcenter_live_runtime,
        running_dispatch_id,
        expected_state="running",
        workspace_id=running_workspace_id,
    )
    assert _task_state(taskcenter_live_runtime, running_task_id) == "running"
    assert running_dispatch_payload["dispatch"]["payload_json"]["runtime"]["hatchet_run_id"] == running_run_id

    hatchet_status_worker_runtime.wait_for_status(running_run_id, "COMPLETED", timeout_seconds=90.0)
    _runtime_tick(taskcenter_live_runtime, workspace_id=running_workspace_id)
    completed_dispatch_payload = _wait_for_dispatch_state(
        taskcenter_live_runtime,
        running_dispatch_id,
        expected_state="succeeded",
        workspace_id=running_workspace_id,
    )
    assert _task_state(taskcenter_live_runtime, running_task_id) == "succeeded"
    assert completed_dispatch_payload["dispatch"]["state"] == "succeeded"

    failing_marker = uuid4().hex[:10]
    failing_run_id = hatchet_status_worker_runtime.trigger_failing(marker=failing_marker)
    hatchet_status_worker_runtime.wait_for_status(failing_run_id, "FAILED", timeout_seconds=60.0)
    failing_workspace_id = str(uuid4())
    failing_task_id, failing_dispatch_id = _create_reconcilable_dispatch(
        taskcenter_live_runtime,
        workspace_id=failing_workspace_id,
        title="Reconcile failed Hatchet workflow",
        run_id=failing_run_id,
    )

    _runtime_tick(taskcenter_live_runtime, workspace_id=failing_workspace_id)
    failed_dispatch_payload = _wait_for_dispatch_state(
        taskcenter_live_runtime,
        failing_dispatch_id,
        expected_state="failed",
        workspace_id=failing_workspace_id,
    )
    assert _task_state(taskcenter_live_runtime, failing_task_id) == "failed"
    assert failed_dispatch_payload["dispatch"]["state"] == "failed"

    cancelled_marker = uuid4().hex[:10]
    cancelled_run_id = hatchet_status_worker_runtime.trigger_running(marker=cancelled_marker)
    cancelled_workspace_id = str(uuid4())
    cancelled_task_id, cancelled_dispatch_id = _create_reconcilable_dispatch(
        taskcenter_live_runtime,
        workspace_id=cancelled_workspace_id,
        title="Reconcile cancelled Hatchet workflow",
        run_id=cancelled_run_id,
    )

    _runtime_tick(taskcenter_live_runtime, workspace_id=cancelled_workspace_id)
    _wait_for_dispatch_state(
        taskcenter_live_runtime,
        cancelled_dispatch_id,
        expected_state="running",
        workspace_id=cancelled_workspace_id,
    )

    hatchet_status_worker_runtime.cancel(cancelled_run_id)
    hatchet_status_worker_runtime.wait_for_status(cancelled_run_id, "CANCELLED", timeout_seconds=60.0)
    _runtime_tick(taskcenter_live_runtime, workspace_id=cancelled_workspace_id)
    cancelled_dispatch_payload = _wait_for_dispatch_state(
        taskcenter_live_runtime,
        cancelled_dispatch_id,
        expected_state="cancelled",
        workspace_id=cancelled_workspace_id,
    )
    assert _task_state(taskcenter_live_runtime, cancelled_task_id) == "cancelled"
    assert cancelled_dispatch_payload["dispatch"]["state"] == "cancelled"
