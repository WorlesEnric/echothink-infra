import logging
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tests.fixtures.blackbox import (
    NGINX_INTERNAL_NETWORK,
    NGINX_PUBLIC_NETWORK,
    OUTLINE_CONTAINER_URL,
    TaskcenterLiveRuntime,
    _destroy_taskcenter_live_database,
    _docker_logs,
    _find_free_local_port,
    _prepare_taskcenter_live_database,
    _remove_container_if_exists,
    _run_docker_container,
    _taskcenter_live_runtime_context,
    _wait_for_hatchet_workflow_registration,
    _wait_for_http_ready,
)


logger = logging.getLogger("tests.taskcenter_live_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def _wait_for_task_state(
    taskcenter_live_runtime,
    *,
    task_id: str,
    expected_state: str,
    timeout_seconds: float = 90.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}
    while time.time() < deadline:
        response = taskcenter_live_runtime.request("GET", f"/api/v1/tasks/{task_id}")
        assert response.status_code == 200
        latest_payload = response.json()
        current_state = latest_payload["task"]["state"]
        logger.info(
            "Polled live Task Center task task_id=%s current_state=%s payload=%s",
            task_id,
            current_state,
            latest_payload,
        )
        if current_state == expected_state:
            return latest_payload
        time.sleep(1)
    raise AssertionError(
        f"Task {task_id} did not reach state={expected_state}; latest={latest_payload}"
    )


def _wait_for_outline_document_count(
    outline_authenticated_context,
    *,
    title: str,
    expected_count: int,
    timeout_seconds: float = 90.0,
) -> list[dict]:
    deadline = time.time() + timeout_seconds
    latest_matches: list[dict] = []

    while time.time() < deadline:
        list_response = outline_authenticated_context.api_request(
            "documents.list",
            {"collectionId": outline_authenticated_context.collection_id},
        )
        assert list_response.status_code == 200
        latest_matches = [
            document
            for document in list_response.json()["data"]
            if document.get("title") == title
        ]
        logger.info(
            "Polled Outline document count title=%s expected=%s actual=%s ids=%s",
            title,
            expected_count,
            len(latest_matches),
            [document.get("id") for document in latest_matches],
        )
        if len(latest_matches) == expected_count:
            return latest_matches
        time.sleep(1)

    raise AssertionError(
        f"Outline documents for title={title!r} never reached count={expected_count}; latest={latest_matches}"
    )


def _wait_for_outline_document_count_at_least(
    outline_authenticated_context,
    *,
    title: str,
    minimum_count: int,
    timeout_seconds: float = 90.0,
) -> list[dict]:
    deadline = time.time() + timeout_seconds
    latest_matches: list[dict] = []

    while time.time() < deadline:
        list_response = outline_authenticated_context.api_request(
            "documents.list",
            {"collectionId": outline_authenticated_context.collection_id},
        )
        assert list_response.status_code == 200
        latest_matches = [
            document
            for document in list_response.json()["data"]
            if document.get("title") == title
        ]
        logger.info(
            "Polled Outline document minimum count title=%s minimum=%s actual=%s ids=%s",
            title,
            minimum_count,
            len(latest_matches),
            [document.get("id") for document in latest_matches],
        )
        if len(latest_matches) >= minimum_count:
            return latest_matches
        time.sleep(1)

    raise AssertionError(
        f"Outline documents for title={title!r} never reached minimum_count={minimum_count}; latest={latest_matches}"
    )


def _wait_for_schedule_last_run_change(
    taskcenter_live_runtime,
    *,
    schedule_id: str,
    previous_last_run_at: str | None,
    timeout_seconds: float = 90.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}

    while time.time() < deadline:
        response = taskcenter_live_runtime.request("GET", f"/api/v1/schedules/{schedule_id}")
        assert response.status_code == 200
        latest_payload = response.json()
        current_last_run_at = latest_payload.get("last_run_at")
        logger.info(
            "Polled Task Center schedule schedule_id=%s previous_last_run_at=%s current_last_run_at=%s next_run_at=%s",
            schedule_id,
            previous_last_run_at,
            current_last_run_at,
            latest_payload.get("next_run_at"),
        )
        if current_last_run_at and current_last_run_at != previous_last_run_at:
            return latest_payload
        time.sleep(1)

    raise AssertionError(
        f"Schedule {schedule_id} never advanced last_run_at beyond {previous_last_run_at}; latest={latest_payload}"
    )


def _build_taskcenter_live_env(
    *,
    blackbox_stack,
    hatchet_live_auth,
    outline_authenticated_context,
    database_url: str,
    runtime_enabled: bool,
    runtime_poll_interval_seconds: float,
) -> dict[str, str]:
    return {
        "DATABASE_URL": database_url,
        "HATCHET_API_URL": "http://hatchet-dashboard:8080",
        "HATCHET_CLIENT_TOKEN": hatchet_live_auth.token,
        "HATCHET_CLIENT_SERVER_URL": "http://hatchet-dashboard:8080",
        "HATCHET_CLIENT_HOST_PORT": "hatchet-engine:7070",
        "HATCHET_CLIENT_TLS_STRATEGY": "none",
        "OUTLINE_URL": blackbox_stack.env("OUTLINE_URL"),
        "OUTLINE_INTERNAL_URL": OUTLINE_CONTAINER_URL,
        "OUTLINE_API_TOKEN": outline_authenticated_context.token,
        "RUNTIME_ENABLED": "true" if runtime_enabled else "false",
        "RUNTIME_EXECUTION_MODE": "hatchet",
        "RUNTIME_POLL_INTERVAL_SECONDS": str(runtime_poll_interval_seconds),
        "SECRET_KEY": "taskcenter-blackbox-secret",
        "LOG_LEVEL": "INFO",
        "PYTHONUNBUFFERED": "1",
    }


def _start_shared_taskcenter_api(
    *,
    blackbox_stack,
    taskcenter_test_image: str,
    env: dict[str, str],
    name_prefix: str,
) -> TaskcenterLiveRuntime:
    host_port = _find_free_local_port()
    container_name = f"{name_prefix}-{uuid4().hex[:8]}"
    _run_docker_container(
        name=container_name,
        image=taskcenter_test_image,
        network=NGINX_PUBLIC_NETWORK,
        additional_networks=[NGINX_INTERNAL_NETWORK],
        env=env,
        publish_port=(host_port, 8000),
    )
    runtime = TaskcenterLiveRuntime(
        stack=blackbox_stack,
        base_url=f"http://127.0.0.1:{host_port}",
        container_name=container_name,
        worker_container_name="",
    )
    _wait_for_http_ready(
        blackbox_stack,
        f"{runtime.base_url}/health",
        headers={},
        timeout_seconds=60.0,
    )
    return runtime


def _start_shared_taskcenter_worker(
    *,
    taskcenter_test_image: str,
    env: dict[str, str],
    hatchet_live_auth,
    name_prefix: str,
) -> str:
    container_name = f"{name_prefix}-{uuid4().hex[:8]}"
    _run_docker_container(
        name=container_name,
        image=taskcenter_test_image,
        network=NGINX_INTERNAL_NETWORK,
        env=env,
        command=["python", "worker.py"],
    )
    _wait_for_hatchet_workflow_registration(
        token=hatchet_live_auth.token,
        workflow_name="taskcenter-dispatch",
    )
    return container_name


def _stop_live_taskcenter_container(container_name: str) -> None:
    if not container_name:
        return
    logger.info(
        "Stopping shared live Task Center container=%s logs=%s",
        container_name,
        _docker_logs(container_name)[:1200],
    )
    _remove_container_if_exists(container_name)


def test_taskcenter_live_api_health_intake_and_tick_execute_outline_create_via_real_hatchet(
    taskcenter_live_runtime,
    outline_authenticated_context,
) -> None:
    health_response = taskcenter_live_runtime.request("GET", "/health")
    ready_response = taskcenter_live_runtime.request("GET", "/ready")
    logger.info(
        "Task Center live probes health=%s ready=%s",
        health_response.json(),
        ready_response.json(),
    )
    assert health_response.status_code == 200
    assert health_response.json() == {"status": "ok"}
    assert ready_response.status_code == 200
    assert ready_response.json() == {"ready": True}

    workspace_id = str(uuid4())
    document_title = f"Task Center Live {uuid4().hex[:10]}"
    document_text = "Created through live Task Center -> Hatchet -> Outline blackbox."

    logger.info(
        "Posting live runtime intake workspace_id=%s collection_id=%s title=%s",
        workspace_id,
        outline_authenticated_context.collection_id,
        document_title,
    )
    intake_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/runtime/intake",
        json_body={
            "workspace_id": workspace_id,
            "title": f"Create Outline document {document_title}",
            "objective": "Create a real Outline document through the live runtime pipeline.",
            "task_type": "outline.document.create",
            "context_json": {
                "collection_id": outline_authenticated_context.collection_id,
                "title": document_title,
                "text": document_text,
                "publish": True,
            },
        },
    )
    assert intake_response.status_code == 201
    intake_payload = intake_response.json()
    root_task_id = intake_payload["root_task_id"]
    logger.info("Live runtime intake root_task_id=%s payload=%s", root_task_id, intake_payload)
    assert len(intake_payload["task_ids"]) == 2

    dag_before_tick = taskcenter_live_runtime.request(
        "GET",
        f"/api/v1/tasks/{root_task_id}/dag",
    )
    assert dag_before_tick.status_code == 200
    dag_before_tick_payload = dag_before_tick.json()
    logger.info("Live runtime DAG before tick=%s", dag_before_tick_payload)
    assert len(dag_before_tick_payload["nodes"]) == 2

    tick_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/runtime/tick?workspace_id={workspace_id}",
    )
    assert tick_response.status_code == 200
    tick_payload = tick_response.json()
    logger.info("Live runtime first tick payload=%s", tick_payload)
    assert tick_payload["planned_dispatch_count"] == 1
    assert tick_payload["submitted_dispatch_count"] == 1

    deadline = time.time() + 90.0
    latest_dag_payload = dag_before_tick_payload
    while time.time() < deadline:
        latest_dag_response = taskcenter_live_runtime.request(
            "GET",
            f"/api/v1/tasks/{root_task_id}/dag",
        )
        assert latest_dag_response.status_code == 200
        latest_dag_payload = latest_dag_response.json()
        states_by_type = {
            node["task_type"]: node["state"] for node in latest_dag_payload["nodes"]
        }
        logger.info("Live runtime task states=%s", states_by_type)
        if (
            states_by_type.get("outline.document.create") == "succeeded"
            and states_by_type.get("outline.document.create.execute") == "succeeded"
        ):
            break
        time.sleep(1)

    final_states_by_type = {
        node["task_type"]: node["state"] for node in latest_dag_payload["nodes"]
    }
    assert final_states_by_type["outline.document.create"] == "succeeded"
    assert final_states_by_type["outline.document.create.execute"] == "succeeded"

    idle_tick_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/runtime/tick?workspace_id={workspace_id}",
    )
    assert idle_tick_response.status_code == 200
    logger.info("Live runtime idle tick payload=%s", idle_tick_response.json())
    assert idle_tick_response.json()["submitted_dispatch_count"] == 0

    outline_list_response = outline_authenticated_context.api_request(
        "documents.list",
        {"collectionId": outline_authenticated_context.collection_id},
    )
    assert outline_list_response.status_code == 200
    outline_documents = outline_list_response.json()["data"]
    logger.info("Live runtime Outline documents count=%s", len(outline_documents))
    matching_documents = [
        document for document in outline_documents if document.get("title") == document_title
    ]
    assert len(matching_documents) == 1
    document_id = matching_documents[0]["id"]

    outline_delete_response = outline_authenticated_context.api_request(
        "documents.delete",
        {"id": document_id},
    )
    assert outline_delete_response.status_code == 200
    assert outline_delete_response.json()["success"] is True


def test_taskcenter_live_schedule_promotes_due_outline_execution_and_creates_document(
    taskcenter_live_runtime,
    outline_authenticated_context,
) -> None:
    workspace_id = str(uuid4())
    document_title = f"Scheduled Outline {uuid4().hex[:10]}"
    document_text = "Created after a due Task Center schedule promotion."

    logger.info(
        "Creating scheduled Outline execute task workspace_id=%s collection_id=%s title=%s",
        workspace_id,
        outline_authenticated_context.collection_id,
        document_title,
    )
    root_task_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/tasks/",
        json_body={
            "workspace_id": workspace_id,
            "title": f"Schedule create {document_title}",
            "objective": "Create the Outline document when the live schedule becomes due.",
            "task_type": "outline.document.create",
            "state": "scheduled",
            "assigned_execution_family": "outline",
            "context_json": {"document_title": document_title},
        },
    )
    assert root_task_response.status_code == 201
    root_task_id = root_task_response.json()["id"]

    execute_task_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/tasks/",
        json_body={
            "workspace_id": workspace_id,
            "parent_task_id": root_task_id,
            "title": f"Execute scheduled create {document_title}",
            "objective": "Call the live Outline API after the schedule fires.",
            "task_type": "outline.document.create.execute",
            "state": "scheduled",
            "assigned_execution_family": "outline",
            "context_json": {
                "action": "documents.create",
                "collection_id": outline_authenticated_context.collection_id,
                "title": document_title,
                "text": document_text,
                "publish": True,
            },
        },
    )
    assert execute_task_response.status_code == 201
    execute_task_id = execute_task_response.json()["id"]

    due_schedule_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/schedules/",
        json_body={
            "task_id": execute_task_id,
            "workspace_id": workspace_id,
            "schedule_type": "once",
            "next_run_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
            "enabled": True,
            "config_json": {},
        },
    )
    assert due_schedule_response.status_code == 201
    schedule_id = due_schedule_response.json()["id"]

    tick_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/runtime/tick?workspace_id={workspace_id}",
    )
    assert tick_response.status_code == 200
    tick_payload = tick_response.json()
    logger.info("Live schedule tick payload=%s", tick_payload)
    assert tick_payload["promoted_schedule_count"] == 1
    assert tick_payload["planned_dispatch_count"] == 1
    assert tick_payload["submitted_dispatch_count"] == 1

    execute_task_payload = _wait_for_task_state(
        taskcenter_live_runtime,
        task_id=execute_task_id,
        expected_state="succeeded",
    )
    root_task_payload = _wait_for_task_state(
        taskcenter_live_runtime,
        task_id=root_task_id,
        expected_state="succeeded",
    )
    schedule_detail_response = taskcenter_live_runtime.request(
        "GET",
        f"/api/v1/schedules/{schedule_id}",
    )
    assert schedule_detail_response.status_code == 200
    schedule_detail_payload = schedule_detail_response.json()
    logger.info(
        "Scheduled execution completed root=%s execute=%s schedule=%s",
        root_task_payload,
        execute_task_payload,
        schedule_detail_payload,
    )
    assert schedule_detail_payload["enabled"] is False
    assert schedule_detail_payload["last_run_at"] is not None
    assert schedule_detail_payload["next_run_at"] is None

    outline_list_response = outline_authenticated_context.api_request(
        "documents.list",
        {"collectionId": outline_authenticated_context.collection_id},
    )
    assert outline_list_response.status_code == 200
    matching_documents = [
        document
        for document in outline_list_response.json()["data"]
        if document.get("title") == document_title
    ]
    assert len(matching_documents) == 1
    document_id = matching_documents[0]["id"]

    outline_delete_response = outline_authenticated_context.api_request(
        "documents.delete",
        {"id": document_id},
    )
    assert outline_delete_response.status_code == 200
    assert outline_delete_response.json()["success"] is True


def test_taskcenter_live_background_runtime_loop_auto_promotes_due_schedule_without_manual_tick(
    blackbox_stack,
    hatchet_live_auth,
    outline_authenticated_context,
    taskcenter_test_image,
) -> None:
    _ = taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
        env_overrides={
            "RUNTIME_ENABLED": "true",
            "RUNTIME_POLL_INTERVAL_SECONDS": "0.5",
        },
    ) as taskcenter_live_runtime:
        workspace_id = str(uuid4())
        document_title = f"Auto Runtime Outline {uuid4().hex[:10]}"
        document_text = "Created by the background Task Center runtime loop without calling /runtime/tick."

        logger.info(
            "Creating once schedule for background runtime loop workspace_id=%s title=%s without any manual tick",
            workspace_id,
            document_title,
        )
        root_task_response = taskcenter_live_runtime.request(
            "POST",
            "/api/v1/tasks/",
            json_body={
                "workspace_id": workspace_id,
                "title": f"Auto schedule create {document_title}",
                "objective": "Verify the background runtime loop promotes and executes due schedules on its own.",
                "task_type": "outline.document.create",
                "state": "scheduled",
                "assigned_execution_family": "outline",
                "context_json": {"document_title": document_title},
            },
        )
        assert root_task_response.status_code == 201
        root_task_id = root_task_response.json()["id"]

        execute_task_response = taskcenter_live_runtime.request(
            "POST",
            "/api/v1/tasks/",
            json_body={
                "workspace_id": workspace_id,
                "parent_task_id": root_task_id,
                "title": f"Auto execute create {document_title}",
                "objective": "Create the Outline document once the runtime loop notices the due schedule.",
                "task_type": "outline.document.create.execute",
                "state": "scheduled",
                "assigned_execution_family": "outline",
                "context_json": {
                    "action": "documents.create",
                    "collection_id": outline_authenticated_context.collection_id,
                    "title": document_title,
                    "text": document_text,
                    "publish": True,
                },
            },
        )
        assert execute_task_response.status_code == 201
        execute_task_id = execute_task_response.json()["id"]

        schedule_response = taskcenter_live_runtime.request(
            "POST",
            "/api/v1/schedules/",
            json_body={
                "task_id": execute_task_id,
                "workspace_id": workspace_id,
                "schedule_type": "once",
                "next_run_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
                "enabled": True,
                "config_json": {},
            },
        )
        assert schedule_response.status_code == 201
        schedule_id = schedule_response.json()["id"]

        execute_task_payload = _wait_for_task_state(
            taskcenter_live_runtime,
            task_id=execute_task_id,
            expected_state="succeeded",
        )
        root_task_payload = _wait_for_task_state(
            taskcenter_live_runtime,
            task_id=root_task_id,
            expected_state="succeeded",
        )
        schedule_detail_response = taskcenter_live_runtime.request(
            "GET",
            f"/api/v1/schedules/{schedule_id}",
        )
        assert schedule_detail_response.status_code == 200
        schedule_detail_payload = schedule_detail_response.json()
        logger.info(
            "Background runtime loop completed root=%s execute=%s schedule=%s",
            root_task_payload,
            execute_task_payload,
            schedule_detail_payload,
        )
        assert schedule_detail_payload["enabled"] is False
        assert schedule_detail_payload["last_run_at"] is not None
        assert schedule_detail_payload["next_run_at"] is None

        matching_documents = _wait_for_outline_document_count(
            outline_authenticated_context,
            title=document_title,
            expected_count=1,
        )
        first_last_run_at = schedule_detail_payload["last_run_at"]
        time.sleep(2.5)

        stable_schedule_response = taskcenter_live_runtime.request(
            "GET",
            f"/api/v1/schedules/{schedule_id}",
        )
        assert stable_schedule_response.status_code == 200
        stable_schedule_payload = stable_schedule_response.json()
        stable_documents = _wait_for_outline_document_count(
            outline_authenticated_context,
            title=document_title,
            expected_count=1,
            timeout_seconds=10.0,
        )
        logger.info(
            "Background runtime loop stability check schedule=%s documents=%s",
            stable_schedule_payload,
            stable_documents,
        )
        assert stable_schedule_payload["enabled"] is False
        assert stable_schedule_payload["next_run_at"] is None
        assert stable_schedule_payload["last_run_at"] == first_last_run_at
        assert len(stable_documents) == 1

        outline_delete_response = outline_authenticated_context.api_request(
            "documents.delete",
            {"id": matching_documents[0]["id"]},
        )
        assert outline_delete_response.status_code == 200
        assert outline_delete_response.json()["success"] is True


def test_taskcenter_live_background_runtime_loop_rearms_interval_schedule_without_duplicate_burst(
    blackbox_stack,
    hatchet_live_auth,
    outline_authenticated_context,
    taskcenter_test_image,
) -> None:
    _ = taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
        env_overrides={
            "RUNTIME_ENABLED": "true",
            "RUNTIME_POLL_INTERVAL_SECONDS": "0.5",
        },
    ) as taskcenter_live_runtime:
        workspace_id = str(uuid4())
        document_title = f"Recurring Outline {uuid4().hex[:10]}"
        document_text = "Created by a recurring Task Center interval schedule."
        created_document_ids: list[str] = []

        try:
            logger.info(
                "Creating recurring live Outline execute task workspace_id=%s title=%s",
                workspace_id,
                document_title,
            )
            execute_task_response = taskcenter_live_runtime.request(
                "POST",
                "/api/v1/tasks/",
                json_body={
                    "workspace_id": workspace_id,
                    "title": f"Recurring create {document_title}",
                    "objective": "Verify the runtime loop re-arms recurring schedules without duplicate bursts.",
                    "task_type": "outline.document.create.execute",
                    "state": "scheduled",
                    "assigned_execution_family": "outline",
                    "context_json": {
                        "action": "documents.create",
                        "collection_id": outline_authenticated_context.collection_id,
                        "title": document_title,
                        "text": document_text,
                        "publish": True,
                    },
                },
            )
            assert execute_task_response.status_code == 201
            execute_task_id = execute_task_response.json()["id"]

            schedule_response = taskcenter_live_runtime.request(
                "POST",
                "/api/v1/schedules/",
                json_body={
                    "task_id": execute_task_id,
                    "workspace_id": workspace_id,
                    "schedule_type": "interval",
                    "next_run_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),
                    "enabled": True,
                    "config_json": {"interval_seconds": 4},
                },
            )
            assert schedule_response.status_code == 201
            schedule_id = schedule_response.json()["id"]

            first_documents = _wait_for_outline_document_count(
                outline_authenticated_context,
                title=document_title,
                expected_count=1,
            )
            created_document_ids = [document["id"] for document in first_documents]
            first_schedule_response = taskcenter_live_runtime.request(
                "GET",
                f"/api/v1/schedules/{schedule_id}",
            )
            assert first_schedule_response.status_code == 200
            first_schedule_payload = first_schedule_response.json()
            logger.info(
                "Recurring schedule first execution schedule=%s documents=%s",
                first_schedule_payload,
                first_documents,
            )
            first_last_run_at = first_schedule_payload["last_run_at"]
            assert first_schedule_payload["enabled"] is True
            assert first_last_run_at is not None
            assert first_schedule_payload["next_run_at"] is not None

            second_schedule_payload = _wait_for_schedule_last_run_change(
                taskcenter_live_runtime,
                schedule_id=schedule_id,
                previous_last_run_at=first_last_run_at,
                timeout_seconds=45.0,
            )
            second_documents = _wait_for_outline_document_count(
                outline_authenticated_context,
                title=document_title,
                expected_count=2,
                timeout_seconds=45.0,
            )
            created_document_ids = [document["id"] for document in second_documents]
            logger.info(
                "Recurring schedule second execution schedule=%s documents=%s",
                second_schedule_payload,
                second_documents,
            )
            assert second_schedule_payload["enabled"] is True
            assert second_schedule_payload["last_run_at"] != first_last_run_at
            assert second_schedule_payload["next_run_at"] is not None

            time.sleep(1.5)
            stable_documents = _wait_for_outline_document_count(
                outline_authenticated_context,
                title=document_title,
                expected_count=2,
                timeout_seconds=10.0,
            )
            stable_schedule_response = taskcenter_live_runtime.request(
                "GET",
                f"/api/v1/schedules/{schedule_id}",
            )
            assert stable_schedule_response.status_code == 200
            stable_schedule_payload = stable_schedule_response.json()
            logger.info(
                "Recurring schedule duplicate-burst guard schedule=%s documents=%s",
                stable_schedule_payload,
                stable_documents,
            )
            assert stable_schedule_payload["last_run_at"] == second_schedule_payload["last_run_at"]
            assert len(stable_documents) == 2
        finally:
            cleanup_response = outline_authenticated_context.api_request(
                "documents.list",
                {"collectionId": outline_authenticated_context.collection_id},
            )
            if cleanup_response.status_code == 200:
                matching_documents = [
                    document
                    for document in cleanup_response.json()["data"]
                    if document.get("title") == document_title
                ]
                for document in matching_documents:
                    outline_authenticated_context.api_request(
                        "documents.delete",
                        {"id": document["id"]},
                    )


def test_taskcenter_live_interval_schedule_sustains_three_runs_without_drifting_into_a_burst(
    blackbox_stack,
    hatchet_live_auth,
    outline_authenticated_context,
    taskcenter_test_image,
) -> None:
    _ = taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
        env_overrides={
            "RUNTIME_ENABLED": "true",
            "RUNTIME_POLL_INTERVAL_SECONDS": "0.5",
        },
    ) as taskcenter_live_runtime:
        workspace_id = str(uuid4())
        document_title = f"Interval Drift Outline {uuid4().hex[:10]}"
        document_text = "Created repeatedly so the live runtime can prove interval cadence stability."

        try:
            execute_task_response = taskcenter_live_runtime.request(
                "POST",
                "/api/v1/tasks/",
                json_body={
                    "workspace_id": workspace_id,
                    "title": f"Interval create {document_title}",
                    "objective": "Verify three interval executions happen on cadence without collapsing into a burst.",
                    "task_type": "outline.document.create.execute",
                    "state": "scheduled",
                    "assigned_execution_family": "outline",
                    "context_json": {
                        "action": "documents.create",
                        "collection_id": outline_authenticated_context.collection_id,
                        "title": document_title,
                        "text": document_text,
                        "publish": True,
                    },
                },
            )
            assert execute_task_response.status_code == 201
            execute_task_id = execute_task_response.json()["id"]

            schedule_response = taskcenter_live_runtime.request(
                "POST",
                "/api/v1/schedules/",
                json_body={
                    "task_id": execute_task_id,
                    "workspace_id": workspace_id,
                    "schedule_type": "interval",
                    "next_run_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),
                    "enabled": True,
                    "config_json": {"interval_seconds": 3},
                },
            )
            assert schedule_response.status_code == 201
            schedule_id = schedule_response.json()["id"]

            first_documents = _wait_for_outline_document_count_at_least(
                outline_authenticated_context,
                title=document_title,
                minimum_count=1,
                timeout_seconds=90.0,
            )
            baseline_document_count = len(first_documents)
            first_schedule_response = taskcenter_live_runtime.request(
                "GET",
                f"/api/v1/schedules/{schedule_id}",
            )
            assert first_schedule_response.status_code == 200
            first_schedule_payload = first_schedule_response.json()
            first_last_run_at = first_schedule_payload["last_run_at"]
            assert first_last_run_at is not None

            second_schedule_payload = _wait_for_schedule_last_run_change(
                taskcenter_live_runtime,
                schedule_id=schedule_id,
                previous_last_run_at=first_last_run_at,
                timeout_seconds=60.0,
            )
            second_documents = _wait_for_outline_document_count(
                outline_authenticated_context,
                title=document_title,
                expected_count=baseline_document_count + 1,
                timeout_seconds=60.0,
            )
            second_last_run_at = second_schedule_payload["last_run_at"]

            third_schedule_payload = _wait_for_schedule_last_run_change(
                taskcenter_live_runtime,
                schedule_id=schedule_id,
                previous_last_run_at=second_last_run_at,
                timeout_seconds=60.0,
            )
            third_documents = _wait_for_outline_document_count(
                outline_authenticated_context,
                title=document_title,
                expected_count=baseline_document_count + 2,
                timeout_seconds=60.0,
            )

            first_ts = datetime.fromisoformat(first_last_run_at)
            second_ts = datetime.fromisoformat(second_last_run_at)
            third_ts = datetime.fromisoformat(third_schedule_payload["last_run_at"])
            first_delta = (second_ts - first_ts).total_seconds()
            second_delta = (third_ts - second_ts).total_seconds()
            logger.info(
                "Task Center interval cadence schedule_id=%s first=%s second=%s third=%s first_delta=%s second_delta=%s docs=%s/%s/%s",
                schedule_id,
                first_last_run_at,
                second_last_run_at,
                third_schedule_payload["last_run_at"],
                first_delta,
                second_delta,
                first_documents,
                second_documents,
                third_documents,
            )

            assert 2.0 <= first_delta <= 8.0
            assert 2.0 <= second_delta <= 8.0
            assert len(first_documents) == baseline_document_count
            assert len(second_documents) == baseline_document_count + 1
            assert len(third_documents) == baseline_document_count + 2

            next_run_at_raw = third_schedule_payload.get("next_run_at")
            if next_run_at_raw:
                remaining_until_next = (
                    datetime.fromisoformat(next_run_at_raw) - datetime.now(timezone.utc)
                ).total_seconds()
                if remaining_until_next > 0.5:
                    time.sleep(min(0.8, remaining_until_next - 0.3))
            stable_schedule_response = taskcenter_live_runtime.request(
                "GET",
                f"/api/v1/schedules/{schedule_id}",
            )
            assert stable_schedule_response.status_code == 200
            stable_schedule_payload = stable_schedule_response.json()
            assert stable_schedule_payload["last_run_at"] == third_schedule_payload["last_run_at"]
            stable_list_response = outline_authenticated_context.api_request(
                "documents.list",
                {"collectionId": outline_authenticated_context.collection_id},
            )
            assert stable_list_response.status_code == 200
            stable_documents = [
                document
                for document in stable_list_response.json()["data"]
                if document.get("title") == document_title
            ]
            assert len(stable_documents) == baseline_document_count + 2
        finally:
            cleanup_response = outline_authenticated_context.api_request(
                "documents.list",
                {"collectionId": outline_authenticated_context.collection_id},
            )
            if cleanup_response.status_code == 200:
                for document in cleanup_response.json()["data"]:
                    if document.get("title") == document_title:
                        outline_authenticated_context.api_request(
                            "documents.delete",
                            {"id": document["id"]},
                        )


def test_taskcenter_live_due_once_schedule_recovers_after_restart_without_duplicate_replay(
    blackbox_stack,
    hatchet_live_auth,
    outline_authenticated_context,
    taskcenter_test_image,
) -> None:
    database = _prepare_taskcenter_live_database(blackbox_stack.env_values)
    worker_container_name = ""
    bootstrap_runtime: TaskcenterLiveRuntime | None = None
    recovery_runtime: TaskcenterLiveRuntime | None = None
    replay_guard_runtime: TaskcenterLiveRuntime | None = None
    document_title = f"Restart Recovery Outline {uuid4().hex[:10]}"
    document_text = "Created after Task Center restarted and replayed a persisted due schedule."

    try:
        bootstrap_env = _build_taskcenter_live_env(
            blackbox_stack=blackbox_stack,
            hatchet_live_auth=hatchet_live_auth,
            outline_authenticated_context=outline_authenticated_context,
            database_url=database.database_url,
            runtime_enabled=False,
            runtime_poll_interval_seconds=0.5,
        )
        runtime_env = _build_taskcenter_live_env(
            blackbox_stack=blackbox_stack,
            hatchet_live_auth=hatchet_live_auth,
            outline_authenticated_context=outline_authenticated_context,
            database_url=database.database_url,
            runtime_enabled=True,
            runtime_poll_interval_seconds=0.5,
        )
        worker_container_name = _start_shared_taskcenter_worker(
            taskcenter_test_image=taskcenter_test_image,
            env=runtime_env,
            hatchet_live_auth=hatchet_live_auth,
            name_prefix="echothink-taskcenter-restart-worker",
        )
        bootstrap_runtime = _start_shared_taskcenter_api(
            blackbox_stack=blackbox_stack,
            taskcenter_test_image=taskcenter_test_image,
            env=bootstrap_env,
            name_prefix="echothink-taskcenter-restart-bootstrap",
        )

        workspace_id = str(uuid4())
        execute_task_response = bootstrap_runtime.request(
            "POST",
            "/api/v1/tasks/",
            json_body={
                "workspace_id": workspace_id,
                "title": f"Restart create {document_title}",
                "objective": "Verify a persisted due once schedule executes after Task Center restarts.",
                "task_type": "outline.document.create.execute",
                "state": "scheduled",
                "assigned_execution_family": "outline",
                "context_json": {
                    "action": "documents.create",
                    "collection_id": outline_authenticated_context.collection_id,
                    "title": document_title,
                    "text": document_text,
                    "publish": True,
                },
            },
        )
        assert execute_task_response.status_code == 201
        execute_task_id = execute_task_response.json()["id"]

        schedule_response = bootstrap_runtime.request(
            "POST",
            "/api/v1/schedules/",
            json_body={
                "task_id": execute_task_id,
                "workspace_id": workspace_id,
                "schedule_type": "once",
                "next_run_at": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat(),
                "enabled": True,
                "config_json": {},
            },
        )
        assert schedule_response.status_code == 201
        schedule_id = schedule_response.json()["id"]

        no_documents_yet = _wait_for_outline_document_count(
            outline_authenticated_context,
            title=document_title,
            expected_count=0,
            timeout_seconds=10.0,
        )
        assert no_documents_yet == []

        _stop_live_taskcenter_container(bootstrap_runtime.container_name)
        bootstrap_runtime = None

        recovery_runtime = _start_shared_taskcenter_api(
            blackbox_stack=blackbox_stack,
            taskcenter_test_image=taskcenter_test_image,
            env=runtime_env,
            name_prefix="echothink-taskcenter-restart-recovery",
        )
        execute_task_payload = _wait_for_task_state(
            recovery_runtime,
            task_id=execute_task_id,
            expected_state="succeeded",
        )
        recovered_documents = _wait_for_outline_document_count(
            outline_authenticated_context,
            title=document_title,
            expected_count=1,
        )
        recovered_schedule_response = recovery_runtime.request(
            "GET",
            f"/api/v1/schedules/{schedule_id}",
        )
        assert recovered_schedule_response.status_code == 200
        recovered_schedule_payload = recovered_schedule_response.json()
        logger.info(
            "Recovered due once schedule execute_task=%s schedule=%s documents=%s",
            execute_task_payload,
            recovered_schedule_payload,
            recovered_documents,
        )
        assert recovered_schedule_payload["enabled"] is False
        assert recovered_schedule_payload["last_run_at"] is not None
        assert recovered_schedule_payload["next_run_at"] is None
        first_last_run_at = recovered_schedule_payload["last_run_at"]

        _stop_live_taskcenter_container(recovery_runtime.container_name)
        recovery_runtime = None

        replay_guard_runtime = _start_shared_taskcenter_api(
            blackbox_stack=blackbox_stack,
            taskcenter_test_image=taskcenter_test_image,
            env=runtime_env,
            name_prefix="echothink-taskcenter-restart-replay-guard",
        )
        time.sleep(2.5)
        stable_documents = _wait_for_outline_document_count(
            outline_authenticated_context,
            title=document_title,
            expected_count=1,
            timeout_seconds=10.0,
        )
        stable_schedule_response = replay_guard_runtime.request(
            "GET",
            f"/api/v1/schedules/{schedule_id}",
        )
        assert stable_schedule_response.status_code == 200
        stable_schedule_payload = stable_schedule_response.json()
        logger.info(
            "Replay guard after restart schedule=%s documents=%s",
            stable_schedule_payload,
            stable_documents,
        )
        assert stable_schedule_payload["last_run_at"] == first_last_run_at
        assert stable_schedule_payload["enabled"] is False
        assert stable_schedule_payload["next_run_at"] is None
    finally:
        cleanup_response = outline_authenticated_context.api_request(
            "documents.list",
            {"collectionId": outline_authenticated_context.collection_id},
        )
        if cleanup_response.status_code == 200:
            for document in cleanup_response.json()["data"]:
                if document.get("title") == document_title:
                    outline_authenticated_context.api_request(
                        "documents.delete",
                        {"id": document["id"]},
                    )
        if bootstrap_runtime is not None:
            _stop_live_taskcenter_container(bootstrap_runtime.container_name)
        if recovery_runtime is not None:
            _stop_live_taskcenter_container(recovery_runtime.container_name)
        if replay_guard_runtime is not None:
            _stop_live_taskcenter_container(replay_guard_runtime.container_name)
        _stop_live_taskcenter_container(worker_container_name)
        _destroy_taskcenter_live_database(
            blackbox_stack.env_values,
            database=database,
        )


def test_taskcenter_live_two_runtime_instances_do_not_duplicate_one_due_once_schedule(
    blackbox_stack,
    hatchet_live_auth,
    outline_authenticated_context,
    taskcenter_test_image,
) -> None:
    database = _prepare_taskcenter_live_database(blackbox_stack.env_values)
    worker_container_name = ""
    runtime_a: TaskcenterLiveRuntime | None = None
    runtime_b: TaskcenterLiveRuntime | None = None
    document_title = f"Multi Runtime Outline {uuid4().hex[:10]}"
    document_text = "Created exactly once while two Task Center runtime loops were polling the same database."

    try:
        runtime_env = _build_taskcenter_live_env(
            blackbox_stack=blackbox_stack,
            hatchet_live_auth=hatchet_live_auth,
            outline_authenticated_context=outline_authenticated_context,
            database_url=database.database_url,
            runtime_enabled=True,
            runtime_poll_interval_seconds=0.5,
        )
        worker_container_name = _start_shared_taskcenter_worker(
            taskcenter_test_image=taskcenter_test_image,
            env=runtime_env,
            hatchet_live_auth=hatchet_live_auth,
            name_prefix="echothink-taskcenter-multi-worker",
        )
        runtime_a = _start_shared_taskcenter_api(
            blackbox_stack=blackbox_stack,
            taskcenter_test_image=taskcenter_test_image,
            env=runtime_env,
            name_prefix="echothink-taskcenter-multi-a",
        )
        runtime_b = _start_shared_taskcenter_api(
            blackbox_stack=blackbox_stack,
            taskcenter_test_image=taskcenter_test_image,
            env=runtime_env,
            name_prefix="echothink-taskcenter-multi-b",
        )

        workspace_id = str(uuid4())
        execute_task_response = runtime_a.request(
            "POST",
            "/api/v1/tasks/",
            json_body={
                "workspace_id": workspace_id,
                "title": f"Concurrent create {document_title}",
                "objective": "Verify two runtime instances do not double-dispatch the same once schedule.",
                "task_type": "outline.document.create.execute",
                "state": "scheduled",
                "assigned_execution_family": "outline",
                "context_json": {
                    "action": "documents.create",
                    "collection_id": outline_authenticated_context.collection_id,
                    "title": document_title,
                    "text": document_text,
                    "publish": True,
                },
            },
        )
        assert execute_task_response.status_code == 201
        execute_task_id = execute_task_response.json()["id"]

        schedule_response = runtime_a.request(
            "POST",
            "/api/v1/schedules/",
            json_body={
                "task_id": execute_task_id,
                "workspace_id": workspace_id,
                "schedule_type": "once",
                "next_run_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
                "enabled": True,
                "config_json": {},
            },
        )
        assert schedule_response.status_code == 201
        schedule_id = schedule_response.json()["id"]

        task_payload = _wait_for_task_state(
            runtime_a,
            task_id=execute_task_id,
            expected_state="succeeded",
            timeout_seconds=120.0,
        )
        first_documents = _wait_for_outline_document_count(
            outline_authenticated_context,
            title=document_title,
            expected_count=1,
            timeout_seconds=120.0,
        )
        first_schedule_response = runtime_b.request(
            "GET",
            f"/api/v1/schedules/{schedule_id}",
        )
        assert first_schedule_response.status_code == 200
        first_schedule_payload = first_schedule_response.json()
        logger.info(
            "Two runtime instances converged on one once schedule task=%s schedule=%s documents=%s",
            task_payload,
            first_schedule_payload,
            first_documents,
        )
        assert first_schedule_payload["enabled"] is False
        assert first_schedule_payload["last_run_at"] is not None
        first_last_run_at = first_schedule_payload["last_run_at"]

        time.sleep(3.0)
        stable_documents = _wait_for_outline_document_count(
            outline_authenticated_context,
            title=document_title,
            expected_count=1,
            timeout_seconds=15.0,
        )
        stable_schedule_response = runtime_a.request(
            "GET",
            f"/api/v1/schedules/{schedule_id}",
        )
        assert stable_schedule_response.status_code == 200
        stable_schedule_payload = stable_schedule_response.json()
        logger.info(
            "Two runtime duplicate guard schedule=%s documents=%s",
            stable_schedule_payload,
            stable_documents,
        )
        assert stable_schedule_payload["last_run_at"] == first_last_run_at
        assert stable_schedule_payload["enabled"] is False
        assert stable_schedule_payload["next_run_at"] is None
    finally:
        cleanup_response = outline_authenticated_context.api_request(
            "documents.list",
            {"collectionId": outline_authenticated_context.collection_id},
        )
        if cleanup_response.status_code == 200:
            for document in cleanup_response.json()["data"]:
                if document.get("title") == document_title:
                    outline_authenticated_context.api_request(
                        "documents.delete",
                        {"id": document["id"]},
                    )
        if runtime_a is not None:
            _stop_live_taskcenter_container(runtime_a.container_name)
        if runtime_b is not None:
            _stop_live_taskcenter_container(runtime_b.container_name)
        _stop_live_taskcenter_container(worker_container_name)
        _destroy_taskcenter_live_database(
            blackbox_stack.env_values,
            database=database,
        )


def test_taskcenter_live_hourly_cron_schedule_skips_missed_windows_without_catchup_burst(
    blackbox_stack,
    hatchet_live_auth,
    outline_authenticated_context,
    taskcenter_test_image,
) -> None:
    _ = taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
        env_overrides={
            "RUNTIME_ENABLED": "true",
            "RUNTIME_POLL_INTERVAL_SECONDS": "0.5",
        },
    ) as taskcenter_live_runtime:
        workspace_id = str(uuid4())
        document_title = f"Cron Drift Outline {uuid4().hex[:10]}"
        document_text = "Created once from an overdue hourly cron schedule."

        try:
            execute_task_response = taskcenter_live_runtime.request(
                "POST",
                "/api/v1/tasks/",
                json_body={
                    "workspace_id": workspace_id,
                    "title": f"Cron create {document_title}",
                    "objective": "Verify overdue hourly cron schedules advance to the next future slot without catch-up bursts.",
                    "task_type": "outline.document.create.execute",
                    "state": "scheduled",
                    "assigned_execution_family": "outline",
                    "context_json": {
                        "action": "documents.create",
                        "collection_id": outline_authenticated_context.collection_id,
                        "title": document_title,
                        "text": document_text,
                        "publish": True,
                    },
                },
            )
            assert execute_task_response.status_code == 201
            execute_task_id = execute_task_response.json()["id"]

            schedule_response = taskcenter_live_runtime.request(
                "POST",
                "/api/v1/schedules/",
                json_body={
                    "task_id": execute_task_id,
                    "workspace_id": workspace_id,
                    "schedule_type": "cron",
                    "cron_expression": "@hourly",
                    "next_run_at": (datetime.now(timezone.utc) - timedelta(hours=3, minutes=5)).isoformat(),
                    "enabled": True,
                    "config_json": {},
                },
            )
            assert schedule_response.status_code == 201
            schedule_id = schedule_response.json()["id"]

            task_payload = _wait_for_task_state(
                taskcenter_live_runtime,
                task_id=execute_task_id,
                expected_state="succeeded",
                timeout_seconds=120.0,
            )
            first_documents = _wait_for_outline_document_count(
                outline_authenticated_context,
                title=document_title,
                expected_count=1,
                timeout_seconds=120.0,
            )
            first_schedule_response = taskcenter_live_runtime.request(
                "GET",
                f"/api/v1/schedules/{schedule_id}",
            )
            assert first_schedule_response.status_code == 200
            first_schedule_payload = first_schedule_response.json()
            logger.info(
                "Overdue cron schedule executed once task=%s schedule=%s documents=%s",
                task_payload,
                first_schedule_payload,
                first_documents,
            )
            assert first_schedule_payload["enabled"] is True
            assert first_schedule_payload["last_run_at"] is not None
            assert first_schedule_payload["next_run_at"] is not None
            assert datetime.fromisoformat(first_schedule_payload["next_run_at"]) > datetime.now(timezone.utc)
            first_last_run_at = first_schedule_payload["last_run_at"]

            time.sleep(2.5)
            stable_documents = _wait_for_outline_document_count(
                outline_authenticated_context,
                title=document_title,
                expected_count=1,
                timeout_seconds=15.0,
            )
            stable_schedule_response = taskcenter_live_runtime.request(
                "GET",
                f"/api/v1/schedules/{schedule_id}",
            )
            assert stable_schedule_response.status_code == 200
            stable_schedule_payload = stable_schedule_response.json()
            logger.info(
                "Overdue cron schedule catch-up guard schedule=%s documents=%s",
                stable_schedule_payload,
                stable_documents,
            )
            assert stable_schedule_payload["last_run_at"] == first_last_run_at
            assert datetime.fromisoformat(stable_schedule_payload["next_run_at"]) > datetime.now(timezone.utc)
        finally:
            cleanup_response = outline_authenticated_context.api_request(
                "documents.list",
                {"collectionId": outline_authenticated_context.collection_id},
            )
            if cleanup_response.status_code == 200:
                for document in cleanup_response.json()["data"]:
                    if document.get("title") == document_title:
                        outline_authenticated_context.api_request(
                            "documents.delete",
                            {"id": document["id"]},
                        )
