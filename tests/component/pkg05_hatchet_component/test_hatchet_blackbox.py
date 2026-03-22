import logging
import time
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.hatchet_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def test_hatchet_engine_ready_probe_and_dashboard_shell_are_available(blackbox_stack) -> None:
    logger.info("Checking Hatchet engine readiness and dashboard landing page availability")

    engine_ready = blackbox_stack.docker_wget(
        "echothink-hatchet-engine-1",
        "http://localhost:8733/ready",
    )
    dashboard_root = blackbox_stack.docker_exec(
        "echothink-hatchet-dashboard-1",
        "wget -S -qO- http://$HOSTNAME/",
    )
    logger.info(
        "Hatchet engine rc=%s dashboard_html_length=%s",
        engine_ready.returncode,
        len(dashboard_root.stdout),
    )

    assert engine_ready.returncode == 0
    assert "Hatchet" in dashboard_root.stdout


def test_hatchet_dashboard_api_rejects_the_current_client_token_on_http_surface(blackbox_stack) -> None:
    token = blackbox_stack.env("HATCHET_CLIENT_TOKEN")
    logger.info("Calling Hatchet dashboard API with the configured client token")

    response = blackbox_stack.docker_wget(
        "echothink-hatchet-dashboard-1",
        "http://localhost:8080/api/v1/users/current",
        headers={"Authorization": f"Bearer {token}"},
    )
    logger.info(
        "Hatchet dashboard API returned status=%s stderr=%s",
        response.status_code,
        response.stderr.strip(),
    )

    assert response.status_code == 403
    assert response.returncode != 0


def test_hatchet_real_workflow_submission_status_polling_and_worker_callback_close_loop(
    hatchet_live_worker_runtime,
) -> None:
    marker = uuid4().hex[:10]
    logger.info(
        "Triggering real Hatchet workflow workflow_name=%s worker_name=%s marker=%s",
        hatchet_live_worker_runtime.workflow_name,
        hatchet_live_worker_runtime.worker_name,
        marker,
    )
    trigger_payload = hatchet_live_worker_runtime.api_json(
        "POST",
        f"/api/v1/stable/tenants/{hatchet_live_worker_runtime.auth.tenant_id}/workflow-runs/trigger",
        json_body={
            "workflowName": hatchet_live_worker_runtime.workflow_name,
            "input": {
                "value": "live hatchet blackbox",
                "marker": marker,
            },
        },
    )
    workflow_run_id = trigger_payload["run"]["metadata"]["id"]
    logger.info(
        "Submitted live Hatchet run workflow_run_id=%s initial_status=%s",
        workflow_run_id,
        trigger_payload["run"]["status"],
    )

    deadline = time.time() + 60.0
    latest_status = trigger_payload["run"]["status"]
    while time.time() < deadline:
        latest_status = hatchet_live_worker_runtime.api_json(
            "GET",
            f"/api/v1/stable/workflow-runs/{workflow_run_id}/status",
        )
        logger.info("Polled live Hatchet run workflow_run_id=%s status=%s", workflow_run_id, latest_status)
        if latest_status == "COMPLETED":
            break
        time.sleep(1)

    assert latest_status == "COMPLETED"

    details_payload = hatchet_live_worker_runtime.api_json(
        "GET",
        f"/api/v1/stable/workflow-runs/{workflow_run_id}",
    )
    run_output = details_payload["run"]["output"]
    task_outputs = [
        task.get("output") or {}
        for task in details_payload.get("tasks", [])
        if isinstance(task, dict)
    ]
    effective_output = run_output or (task_outputs[0] if task_outputs else {})
    logger.info(
        "Completed live Hatchet run workflow_run_id=%s run_output=%s task_outputs=%s",
        workflow_run_id,
        run_output,
        task_outputs,
    )
    assert details_payload["run"]["status"] == "COMPLETED"
    assert details_payload["tasks"][0]["status"] == "COMPLETED"
    assert effective_output["echo"] == "live hatchet blackbox"
    assert effective_output["marker"] == marker
    assert effective_output["worker_name"] == hatchet_live_worker_runtime.worker_name


def test_hatchet_multi_step_workflow_executes_all_declared_steps_in_one_live_run(
    hatchet_advanced_worker_runtime,
) -> None:
    marker = uuid4().hex[:10]
    logger.info(
        "Triggering live Hatchet multi-step workflow workflow_name=%s marker=%s",
        hatchet_advanced_worker_runtime.multi_step_workflow_name,
        marker,
    )
    workflow_run_id = hatchet_advanced_worker_runtime.trigger_multi_step(
        marker=marker,
        value="multi-step-blackbox",
    )
    final_status = hatchet_advanced_worker_runtime.wait_for_status(
        workflow_run_id,
        "COMPLETED",
        timeout_seconds=90.0,
    )
    details_payload = hatchet_advanced_worker_runtime.details(workflow_run_id)
    logger.info(
        "Completed live Hatchet multi-step run workflow_run_id=%s final_status=%s details=%s",
        workflow_run_id,
        final_status,
        details_payload,
    )

    task_outputs = [
        task.get("output") or {}
        for task in details_payload.get("tasks", [])
        if isinstance(task, dict)
    ]
    step_names = {output.get("step") for output in task_outputs if output}
    markers = {output.get("marker") for output in task_outputs if output}

    assert final_status == "COMPLETED"
    assert details_payload["run"]["status"] == "COMPLETED"
    assert len(details_payload["tasks"]) >= 2
    assert all(task["status"] == "COMPLETED" for task in details_payload["tasks"])
    assert {"step_one", "step_two"} <= step_names
    assert markers == {marker}


def test_hatchet_retry_workflow_retries_once_and_then_completes_with_second_attempt_output(
    hatchet_advanced_worker_runtime,
) -> None:
    marker = uuid4().hex[:10]
    logger.info(
        "Triggering live Hatchet retry workflow workflow_name=%s marker=%s",
        hatchet_advanced_worker_runtime.retry_workflow_name,
        marker,
    )
    workflow_run_id = hatchet_advanced_worker_runtime.trigger_retry(marker=marker)
    final_status = hatchet_advanced_worker_runtime.wait_for_status(
        workflow_run_id,
        "COMPLETED",
        timeout_seconds=90.0,
    )
    details_payload = hatchet_advanced_worker_runtime.details(workflow_run_id)
    run_output = details_payload["run"].get("output") or {}
    task_outputs = [
        task.get("output") or {}
        for task in details_payload.get("tasks", [])
        if isinstance(task, dict)
    ]
    effective_output = run_output or (task_outputs[0] if task_outputs else {})
    logger.info(
        "Completed live Hatchet retry run workflow_run_id=%s final_status=%s effective_output=%s details=%s",
        workflow_run_id,
        final_status,
        effective_output,
        details_payload,
    )

    assert final_status == "COMPLETED"
    assert details_payload["run"]["status"] == "COMPLETED"
    assert effective_output["marker"] == marker
    assert effective_output["attempt"] == 2
    assert effective_output["worker_name"] == hatchet_advanced_worker_runtime.worker_name


def test_hatchet_execution_timeout_turns_a_long_running_workflow_into_a_terminal_failure(
    hatchet_advanced_worker_runtime,
) -> None:
    marker = uuid4().hex[:10]
    logger.info(
        "Triggering live Hatchet timeout workflow workflow_name=%s marker=%s",
        hatchet_advanced_worker_runtime.timeout_workflow_name,
        marker,
    )
    workflow_run_id = hatchet_advanced_worker_runtime.trigger_timeout(marker=marker)
    final_status = hatchet_advanced_worker_runtime.wait_for_status(
        workflow_run_id,
        "FAILED",
        "CANCELLED",
        timeout_seconds=90.0,
    )
    details_payload = hatchet_advanced_worker_runtime.details(workflow_run_id)
    logger.info(
        "Completed live Hatchet timeout run workflow_run_id=%s final_status=%s details=%s",
        workflow_run_id,
        final_status,
        details_payload,
    )

    assert final_status in {"FAILED", "CANCELLED"}
    assert details_payload["run"]["status"] in {"FAILED", "CANCELLED"}
    assert all(task["status"] in {"FAILED", "CANCELLED"} for task in details_payload["tasks"])


def test_hatchet_manual_cancel_marks_a_running_workflow_as_cancelled(
    hatchet_advanced_worker_runtime,
) -> None:
    marker = uuid4().hex[:10]
    logger.info(
        "Triggering live Hatchet cancel workflow workflow_name=%s marker=%s",
        hatchet_advanced_worker_runtime.cancel_workflow_name,
        marker,
    )
    workflow_run_id = hatchet_advanced_worker_runtime.trigger_cancel(marker=marker)
    running_status = hatchet_advanced_worker_runtime.wait_for_status(
        workflow_run_id,
        "RUNNING",
        timeout_seconds=30.0,
    )
    logger.info(
        "Live Hatchet cancel workflow entered running state workflow_run_id=%s status=%s",
        workflow_run_id,
        running_status,
    )
    hatchet_advanced_worker_runtime.cancel(workflow_run_id)
    final_status = hatchet_advanced_worker_runtime.wait_for_status(
        workflow_run_id,
        "CANCELLED",
        timeout_seconds=60.0,
    )
    details_payload = hatchet_advanced_worker_runtime.details(workflow_run_id)
    logger.info(
        "Cancelled live Hatchet run workflow_run_id=%s final_status=%s details=%s",
        workflow_run_id,
        final_status,
        details_payload,
    )

    assert running_status == "RUNNING"
    assert final_status == "CANCELLED"
    assert details_payload["run"]["status"] == "CANCELLED"
