import logging
import time
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.taskcenter_clawcluster_runtime_live_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra, pytest.mark.clawcluster, pytest.mark.e2e]


def _runtime_tick(taskcenter_live_runtime, *, workspace_id: str) -> dict:
    response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/runtime/tick?workspace_id={workspace_id}",
    )
    assert response.status_code == 200
    payload = response.json()
    logger.info("Live clawcluster runtime tick workspace_id=%s payload=%s", workspace_id, payload)
    return payload


def _wait_for_bridge_dispatch(clawcluster_bridge_runtime, *, task_id: str, timeout_seconds: float = 90.0) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}
    while time.time() < deadline:
        latest_payload = clawcluster_bridge_runtime.latest_dispatch()
        logger.info("Polled clawcluster bridge latest payload=%s", latest_payload)
        if latest_payload.get("task_id") == task_id:
            return latest_payload
        time.sleep(1)
    raise AssertionError(f"Clawcluster bridge never received task_id={task_id}; latest={latest_payload}")


def _wait_for_dispatch_state(
    taskcenter_live_runtime,
    dispatch_id: str,
    *,
    expected_state: str,
    timeout_seconds: float = 60.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}
    while time.time() < deadline:
        response = taskcenter_live_runtime.request("GET", f"/api/v1/dispatches/{dispatch_id}")
        assert response.status_code == 200
        latest_payload = response.json()
        current_state = latest_payload["dispatch"]["state"]
        logger.info(
            "Polled live dispatch dispatch_id=%s current_state=%s payload=%s",
            dispatch_id,
            current_state,
            latest_payload,
        )
        if current_state == expected_state:
            return latest_payload
        time.sleep(1)
    raise AssertionError(
        f"Dispatch {dispatch_id} did not reach state={expected_state}; latest={latest_payload}"
    )


def test_taskcenter_live_runtime_transports_clawcluster_dispatch_and_closes_via_callback(
    taskcenter_live_clawcluster_runtime,
    clawcluster_bridge_runtime,
) -> None:
    workspace_id = str(uuid4())
    document_id = f"doc-{uuid4().hex[:8]}"
    create_task_response = taskcenter_live_clawcluster_runtime.request(
        "POST",
        "/api/v1/tasks/",
        json_body={
            "workspace_id": workspace_id,
            "title": "Run agent synthesis through live clawcluster bridge",
            "objective": "Delegate a local document synthesis task through Hatchet into the ClawCluster bridge.",
            "task_type": "agent.synthesis.run",
            "state": "ready",
            "priority": 60,
            "assigned_execution_family": "agent",
            "context_json": {
                "document_id": document_id,
                "prompt": "Summarize the runtime architecture and propose the next edit.",
            },
        },
    )
    assert create_task_response.status_code == 201
    task_id = create_task_response.json()["id"]
    logger.info("Created live clawcluster task task_id=%s workspace_id=%s", task_id, workspace_id)

    tick_payload = _runtime_tick(
        taskcenter_live_clawcluster_runtime,
        workspace_id=workspace_id,
    )
    assert tick_payload["planned_dispatch_count"] == 1
    assert tick_payload["submitted_dispatch_count"] == 1

    bridge_payload = _wait_for_bridge_dispatch(
        clawcluster_bridge_runtime,
        task_id=task_id,
    )
    dispatch_id = bridge_payload["dispatch_id"]
    logger.info("Clawcluster bridge received dispatch_id=%s payload=%s", dispatch_id, bridge_payload)

    assert bridge_payload["workspace_id"] == workspace_id
    assert bridge_payload["execution_family"] == "agent"
    assert bridge_payload["title"] == "Run agent synthesis through live clawcluster bridge"
    assert bridge_payload["context"]["document_id"] == document_id
    assert "prompt" in bridge_payload["context"]

    running_dispatch_payload = _wait_for_dispatch_state(
        taskcenter_live_clawcluster_runtime,
        dispatch_id,
        expected_state="running",
    )
    task_running_response = taskcenter_live_clawcluster_runtime.request(
        "GET",
        f"/api/v1/tasks/{task_id}",
    )
    assert task_running_response.status_code == 200
    logger.info(
        "Clawcluster dispatch is running dispatch=%s task=%s",
        running_dispatch_payload,
        task_running_response.json(),
    )
    assert running_dispatch_payload["dispatch"]["state"] == "running"
    assert task_running_response.json()["task"]["state"] == "running"

    callback_response = taskcenter_live_clawcluster_runtime.request(
        "POST",
        "/api/v1/webhooks/clawcluster",
        json_body={
            "event_type": "task_run.completed",
            "dispatch_id": dispatch_id,
            "task_run_id": f"run-{uuid4().hex[:10]}",
            "workspace_id": workspace_id,
            "timestamp": "2026-03-20T11:20:00Z",
            "result": {"status": "ok", "artifact_count": 1},
        },
    )
    assert callback_response.status_code == 200
    assert len(callback_response.json()) == 1

    succeeded_dispatch_payload = _wait_for_dispatch_state(
        taskcenter_live_clawcluster_runtime,
        dispatch_id,
        expected_state="succeeded",
    )
    task_succeeded_response = taskcenter_live_clawcluster_runtime.request(
        "GET",
        f"/api/v1/tasks/{task_id}",
    )
    events_response = taskcenter_live_clawcluster_runtime.request(
        "GET",
        f"/api/v1/events/?workspace_id={workspace_id}&source_component=clawcluster",
    )
    assert task_succeeded_response.status_code == 200
    assert events_response.status_code == 200
    logger.info(
        "Clawcluster callback closed dispatch=%s task=%s events=%s",
        succeeded_dispatch_payload,
        task_succeeded_response.json(),
        events_response.json(),
    )
    assert succeeded_dispatch_payload["dispatch"]["state"] == "succeeded"
    assert task_succeeded_response.json()["task"]["state"] == "succeeded"
    assert len(events_response.json()) == 1
