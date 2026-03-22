import json
import logging
import subprocess
import time
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from tests.fixtures.blackbox import _docker_logs, _psql_admin


logger = logging.getLogger("tests.taskcenter_outline_runtime_live_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def _runtime_tick(taskcenter_live_runtime, *, workspace_id: str) -> dict:
    tick_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/runtime/tick?workspace_id={workspace_id}",
    )
    assert tick_response.status_code == 200
    tick_payload = tick_response.json()
    logger.info("Runtime tick workspace_id=%s payload=%s", workspace_id, tick_payload)
    return tick_payload


def _taskcenter_live_runtime_database_name(taskcenter_live_runtime) -> str:
    completed = subprocess.run(
        [
            "docker",
            "inspect",
            "--format",
            "{{range .Config.Env}}{{println .}}{{end}}",
            taskcenter_live_runtime.container_name,
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    database_url = next(
        (
            line.split("=", 1)[1].strip()
            for line in completed.stdout.splitlines()
            if line.startswith("DATABASE_URL=")
        ),
        "",
    )
    if not database_url:
        raise AssertionError(
            f"Could not resolve DATABASE_URL from live Task Center container={taskcenter_live_runtime.container_name}"
        )
    return urlsplit(database_url).path.lstrip("/")


def _fetch_runtime_dispatch_snapshot(taskcenter_live_runtime, *, task_ids: list[str]) -> list[dict]:
    if not task_ids:
        return []

    database_name = _taskcenter_live_runtime_database_name(taskcenter_live_runtime)
    sql_task_ids = ", ".join(f"'{task_id}'::uuid" for task_id in task_ids)
    raw_output = _psql_admin(
        taskcenter_live_runtime.stack.env_values,
        db_name=database_name,
        sql=f"""
COPY (
    SELECT COALESCE(json_agg(row_to_json(dispatch_row) ORDER BY dispatch_row.created_at), '[]'::json)::text
    FROM (
        SELECT
            d.id::text AS id,
            d.task_id::text AS task_id,
            d.workspace_id::text AS workspace_id,
            d.target,
            d.execution_family,
            d.state,
            d.payload_json,
            d.created_at,
            d.updated_at,
            COALESCE(
                (
                    SELECT json_agg(row_to_json(attempt_row) ORDER BY attempt_row.attempt_number, attempt_row.started_at)
                    FROM (
                        SELECT
                            da.id::text AS id,
                            da.dispatch_id::text AS dispatch_id,
                            da.attempt_number,
                            da.status,
                            da.response_json,
                            da.started_at,
                            da.completed_at,
                            da.error_message
                        FROM taskcenter.dispatch_attempts AS da
                        WHERE da.dispatch_id = d.id
                        ORDER BY da.attempt_number, da.started_at
                    ) AS attempt_row
                ),
                '[]'::json
            ) AS attempts
        FROM taskcenter.dispatches AS d
        WHERE d.task_id IN ({sql_task_ids})
        ORDER BY d.created_at
    ) AS dispatch_row
) TO STDOUT;
""",
    ).strip()
    if not raw_output:
        return []
    return json.loads(raw_output)


def _collect_runtime_failure_snapshot(
    taskcenter_live_runtime,
    *,
    workspace_id: str,
    root_task_id: str,
    latest_dag_payload: dict,
) -> dict:
    node_ids = [
        str(node["id"])
        for node in latest_dag_payload.get("nodes", [])
        if isinstance(node, dict) and node.get("id")
    ]
    task_details: list[dict] = []
    for task_id in node_ids:
        try:
            response = taskcenter_live_runtime.request("GET", f"/api/v1/tasks/{task_id}")
            task_details.append(
                {
                    "task_id": task_id,
                    "status_code": response.status_code,
                    "payload": response.json() if response.headers.get("content-type", "").startswith("application/json") else response.text,
                }
            )
        except Exception as error:  # pragma: no cover - diagnostic only
            task_details.append({"task_id": task_id, "error": repr(error)})

    try:
        dispatches = _fetch_runtime_dispatch_snapshot(taskcenter_live_runtime, task_ids=node_ids)
    except Exception as error:  # pragma: no cover - diagnostic only
        dispatches = [{"error": repr(error)}]

    return {
        "workspace_id": workspace_id,
        "root_task_id": root_task_id,
        "latest_dag": latest_dag_payload,
        "task_details": task_details,
        "dispatches": dispatches,
        "api_container_name": taskcenter_live_runtime.container_name,
        "worker_container_name": taskcenter_live_runtime.worker_container_name,
        "api_log_tail": _docker_logs(taskcenter_live_runtime.container_name)[-4000:],
        "worker_log_tail": _docker_logs(taskcenter_live_runtime.worker_container_name)[-4000:]
        if taskcenter_live_runtime.worker_container_name
        else "",
    }


def _execute_runtime_outline_task(
    taskcenter_live_runtime,
    *,
    workspace_id: str,
    title: str,
    objective: str,
    task_type: str,
    context_json: dict,
    timeout_seconds: float = 90.0,
) -> dict:
    intake_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/runtime/intake",
        json_body={
            "workspace_id": workspace_id,
            "title": title,
            "objective": objective,
            "task_type": task_type,
            "context_json": context_json,
        },
    )
    assert intake_response.status_code == 201
    root_task_id = intake_response.json()["root_task_id"]
    logger.info("Runtime intake root_task_id=%s payload=%s", root_task_id, intake_response.json())

    _runtime_tick(taskcenter_live_runtime, workspace_id=workspace_id)

    deadline = time.time() + timeout_seconds
    latest_dag_payload = {}
    while time.time() < deadline:
        dag_response = taskcenter_live_runtime.request(
            "GET",
            f"/api/v1/tasks/{root_task_id}/dag",
        )
        assert dag_response.status_code == 200
        latest_dag_payload = dag_response.json()
        states = {node["task_type"] or node["id"]: node["state"] for node in latest_dag_payload["nodes"]}
        logger.info("Runtime DAG states root_task_id=%s states=%s", root_task_id, states)
        if latest_dag_payload["nodes"] and all(
            node["state"] in {"succeeded", "failed", "cancelled"} for node in latest_dag_payload["nodes"]
        ):
            break
        _runtime_tick(taskcenter_live_runtime, workspace_id=workspace_id)
        time.sleep(1)

    if not latest_dag_payload:
        failure_snapshot = _collect_runtime_failure_snapshot(
            taskcenter_live_runtime,
            workspace_id=workspace_id,
            root_task_id=root_task_id,
            latest_dag_payload=latest_dag_payload,
        )
        failure_json = json.dumps(failure_snapshot, ensure_ascii=False, default=str)
        logger.error("Runtime outline task produced no DAG payload snapshot=%s", failure_json)
        raise AssertionError(
            f"Runtime outline task root_task_id={root_task_id} produced no DAG payload. snapshot={failure_json}"
        )

    if not all(node["state"] == "succeeded" for node in latest_dag_payload["nodes"]):
        failure_snapshot = _collect_runtime_failure_snapshot(
            taskcenter_live_runtime,
            workspace_id=workspace_id,
            root_task_id=root_task_id,
            latest_dag_payload=latest_dag_payload,
        )
        failure_json = json.dumps(failure_snapshot, ensure_ascii=False, default=str)
        logger.error("Runtime outline task did not fully succeed snapshot=%s", failure_json)
        raise AssertionError(
            f"Runtime outline task root_task_id={root_task_id} did not fully succeed. snapshot={failure_json}"
        )

    return latest_dag_payload


def test_taskcenter_live_runtime_executes_outline_read_update_history_restore_and_delete(
    taskcenter_live_runtime,
    outline_authenticated_context,
) -> None:
    title_prefix = f"Runtime Outline {uuid4().hex[:10]}"
    initial_title = f"{title_prefix} v1"
    initial_text = "Version 1 body"
    updated_title = f"{title_prefix} v2"
    updated_text = "Version 2 body"

    logger.info(
        "Creating seed Outline document collection_id=%s title=%s",
        outline_authenticated_context.collection_id,
        initial_title,
    )
    create_response = outline_authenticated_context.api_request(
        "documents.create",
        {
            "collectionId": outline_authenticated_context.collection_id,
            "title": initial_title,
            "text": initial_text,
            "publish": True,
        },
    )
    assert create_response.status_code == 200
    document_id = create_response.json()["data"]["id"]

    read_workspace_id = str(uuid4())
    read_dag = _execute_runtime_outline_task(
        taskcenter_live_runtime,
        workspace_id=read_workspace_id,
        title=f"Read {initial_title}",
        objective="Read the current local Outline document payload.",
        task_type="outline.document.read",
        context_json={"document_id": document_id},
    )
    assert {node["task_type"] for node in read_dag["nodes"]} == {
        "outline.document.read",
        "outline.document.read.execute",
    }

    update_workspace_id = str(uuid4())
    update_dag = _execute_runtime_outline_task(
        taskcenter_live_runtime,
        workspace_id=update_workspace_id,
        title=f"Update {initial_title}",
        objective="Apply version 2 content to the Outline document.",
        task_type="outline.document.update",
        context_json={
            "document_id": document_id,
            "title": updated_title,
            "text": updated_text,
            "publish": True,
        },
    )
    assert {node["task_type"] for node in update_dag["nodes"]} == {
        "outline.document.update",
        "outline.document.read.execute",
        "outline.document.update.execute",
    }

    updated_info_response = outline_authenticated_context.api_request("documents.info", {"id": document_id})
    assert updated_info_response.status_code == 200
    updated_info_payload = updated_info_response.json()
    logger.info("Updated Outline info payload=%s", updated_info_payload)
    assert updated_info_payload["data"]["title"] == updated_title
    assert updated_text in updated_info_payload["data"]["text"]

    revisions_response = outline_authenticated_context.api_request(
        "revisions.list",
        {"documentId": document_id},
    )
    assert revisions_response.status_code == 200
    revisions_payload = revisions_response.json()["data"]
    revision_v1 = next(revision for revision in revisions_payload if revision["title"] == initial_title)

    history_workspace_id = str(uuid4())
    history_dag = _execute_runtime_outline_task(
        taskcenter_live_runtime,
        workspace_id=history_workspace_id,
        title=f"List history for {updated_title}",
        objective="List the revision history of the Outline document.",
        task_type="outline.document.history",
        context_json={"document_id": document_id},
    )
    assert {node["task_type"] for node in history_dag["nodes"]} == {
        "outline.document.history",
        "outline.document.history.execute",
    }

    restore_workspace_id = str(uuid4())
    restore_dag = _execute_runtime_outline_task(
        taskcenter_live_runtime,
        workspace_id=restore_workspace_id,
        title=f"Restore {updated_title}",
        objective="Restore the Outline document to the original revision.",
        task_type="outline.document.restore",
        context_json={
            "document_id": document_id,
            "revision_id": revision_v1["id"],
        },
    )
    assert {node["task_type"] for node in restore_dag["nodes"]} == {
        "outline.document.restore",
        "outline.document.restore.execute",
    }

    restored_info_response = outline_authenticated_context.api_request("documents.info", {"id": document_id})
    assert restored_info_response.status_code == 200
    restored_info_payload = restored_info_response.json()
    logger.info("Restored Outline info payload=%s", restored_info_payload)
    assert restored_info_payload["data"]["title"] == initial_title
    assert initial_text in restored_info_payload["data"]["text"]

    delete_workspace_id = str(uuid4())
    delete_dag = _execute_runtime_outline_task(
        taskcenter_live_runtime,
        workspace_id=delete_workspace_id,
        title=f"Delete {initial_title}",
        objective="Delete the local Outline document.",
        task_type="outline.document.delete",
        context_json={"document_id": document_id},
    )
    assert {node["task_type"] for node in delete_dag["nodes"]} == {
        "outline.document.delete",
        "outline.document.delete.execute",
    }

    deleted_info_response = outline_authenticated_context.api_request("documents.info", {"id": document_id})
    assert deleted_info_response.status_code == 200
    deleted_info_payload = deleted_info_response.json()
    logger.info("Deleted Outline info payload=%s", deleted_info_payload)
    assert deleted_info_payload["data"]["deletedAt"] is not None
