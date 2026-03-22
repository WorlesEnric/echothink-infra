import logging
from contextlib import contextmanager
import time
from uuid import uuid4

import bcrypt

import pytest

from tests.fixtures.blackbox import _psql_admin


logger = logging.getLogger("tests.n8n_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra, pytest.mark.infra_focus]

N8N_OWNER_PASSWORD = "Admin123!!"


def _n8n_owner_record(blackbox_stack) -> tuple[str, str]:
    row = _psql_admin(
        blackbox_stack.env_values,
        db_name="n8n",
        sql="""
COPY (
    SELECT "email" || '|' || "password"
    FROM "user"
    WHERE "roleSlug" = 'global:owner'
    ORDER BY "createdAt" ASC
    LIMIT 1
) TO STDOUT;
""",
    ).strip()
    email, password_hash = row.split("|", 1)
    return email, password_hash


def _n8n_cookie(response) -> str:
    header = response.headers["set-cookie"]
    return header.split(";", 1)[0]


def _n8n_request(
    blackbox_stack,
    method: str,
    path: str,
    *,
    session_cookie: str,
    json_body=None,
    data=None,
):
    return blackbox_stack.request(
        method,
        f"http://127.0.0.1:5678{path}",
        headers={"Cookie": session_cookie},
        json_body=json_body,
        data=data,
    )


def _n8n_workflow_webhook_path(blackbox_stack, workflow_id: str) -> str:
    webhook_path = _psql_admin(
        blackbox_stack.env_values,
        db_name="n8n",
        sql=f"""
COPY (
    SELECT "webhookPath"
    FROM webhook_entity
    WHERE "workflowId" = '{workflow_id}'
    LIMIT 1
) TO STDOUT;
""",
    ).strip()
    if not webhook_path:
        raise AssertionError(f"Expected webhook_entity row for workflow_id={workflow_id}")
    return webhook_path


def _cleanup_n8n_workflow(blackbox_stack, *, session_cookie: str, workflow_id: str) -> None:
    detail_response = _n8n_request(
        blackbox_stack,
        "GET",
        f"/rest/workflows/{workflow_id}",
        session_cookie=session_cookie,
    )
    if detail_response.status_code != 200:
        logger.info(
            "Skipping n8n workflow cleanup workflow_id=%s because detail lookup returned status=%s",
            workflow_id,
            detail_response.status_code,
        )
        return

    version_id = detail_response.json()["data"]["versionId"]
    logger.info("Cleaning up n8n workflow_id=%s version_id=%s", workflow_id, version_id)

    deactivate_response = _n8n_request(
        blackbox_stack,
        "POST",
        f"/rest/workflows/{workflow_id}/deactivate",
        session_cookie=session_cookie,
        json_body={"versionId": version_id},
    )
    logger.info(
        "n8n workflow deactivate workflow_id=%s status=%s",
        workflow_id,
        deactivate_response.status_code,
    )

    archive_response = _n8n_request(
        blackbox_stack,
        "POST",
        f"/rest/workflows/{workflow_id}/archive",
        session_cookie=session_cookie,
    )
    logger.info(
        "n8n workflow archive workflow_id=%s status=%s",
        workflow_id,
        archive_response.status_code,
    )

    delete_response = _n8n_request(
        blackbox_stack,
        "DELETE",
        f"/rest/workflows/{workflow_id}",
        session_cookie=session_cookie,
    )
    logger.info(
        "n8n workflow delete workflow_id=%s status=%s payload=%s",
        workflow_id,
        delete_response.status_code,
        delete_response.text,
    )
    assert delete_response.status_code == 200


def _wait_for_workflow_execution(
    blackbox_stack,
    *,
    session_cookie: str,
    workflow_id: str,
    expected_status: str,
    timeout_seconds: float = 30.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_execution = None
    while time.time() < deadline:
        executions_response = _n8n_request(
            blackbox_stack,
            "GET",
            "/rest/executions",
            session_cookie=session_cookie,
        )
        assert executions_response.status_code == 200
        executions_payload = executions_response.json()["data"]["results"]
        latest_execution = next(
            (execution for execution in executions_payload if execution["workflowId"] == workflow_id),
            None,
        )
        logger.info(
            "Polling n8n executions workflow_id=%s expected_status=%s latest_execution=%s",
            workflow_id,
            expected_status,
            latest_execution,
        )
        if latest_execution and latest_execution["status"] == expected_status:
            return latest_execution
        time.sleep(1)

    raise AssertionError(
        f"Workflow {workflow_id} never reached execution status={expected_status}; "
        f"latest_execution={latest_execution}"
    )


def _wait_for_workflow_execution_count(
    blackbox_stack,
    *,
    session_cookie: str,
    workflow_id: str,
    expected_minimum_count: int,
    expected_status: str = "success",
    timeout_seconds: float = 45.0,
) -> list[dict]:
    deadline = time.time() + timeout_seconds
    latest_matching: list[dict] = []
    while time.time() < deadline:
        executions_response = _n8n_request(
            blackbox_stack,
            "GET",
            "/rest/executions",
            session_cookie=session_cookie,
        )
        assert executions_response.status_code == 200
        executions_payload = executions_response.json()["data"]["results"]
        latest_matching = [
            execution
            for execution in executions_payload
            if execution["workflowId"] == workflow_id and execution["status"] == expected_status
        ]
        logger.info(
            "Polling n8n execution count workflow_id=%s expected_minimum_count=%s actual_count=%s execution_ids=%s",
            workflow_id,
            expected_minimum_count,
            len(latest_matching),
            [execution["id"] for execution in latest_matching],
        )
        if len(latest_matching) >= expected_minimum_count:
            return latest_matching
        time.sleep(1)

    raise AssertionError(
        f"Workflow {workflow_id} never reached execution_count>={expected_minimum_count} "
        f"for status={expected_status}; latest_matching={latest_matching}"
    )


@contextmanager
def _n8n_owner_session(blackbox_stack):
    owner_email, original_password_hash = _n8n_owner_record(blackbox_stack)
    temporary_password_hash = bcrypt.hashpw(
        N8N_OWNER_PASSWORD.encode("utf-8"),
        bcrypt.gensalt(rounds=10),
    ).decode("utf-8")
    logger.info("Temporarily resetting n8n owner password for email=%s", owner_email)
    _psql_admin(
        blackbox_stack.env_values,
        db_name="n8n",
        sql=f"""
UPDATE "user"
SET "password" = '{temporary_password_hash}'
WHERE "email" = '{owner_email}';
""",
    )

    try:
        login_response = blackbox_stack.request(
            "POST",
            "http://127.0.0.1:5678/rest/login",
            json_body={
                "emailOrLdapLoginId": owner_email,
                "password": N8N_OWNER_PASSWORD,
            },
        )
        logger.info(
            "n8n owner login email=%s status=%s body=%s",
            owner_email,
            login_response.status_code,
            login_response.text[:400],
        )
        assert login_response.status_code == 200
        yield owner_email, _n8n_cookie(login_response)
    finally:
        logger.info("Restoring original n8n owner password hash for email=%s", owner_email)
        _psql_admin(
            blackbox_stack.env_values,
            db_name="n8n",
            sql=f"""
UPDATE "user"
SET "password" = '{original_password_hash}'
WHERE "email" = '{owner_email}';
""",
        )


def test_n8n_health_and_public_settings_are_available(blackbox_stack) -> None:
    logger.info("Checking n8n health and reading the public settings document")

    health_response = blackbox_stack.request("GET", "http://127.0.0.1:5678/healthz")
    settings_response = blackbox_stack.request("GET", "http://127.0.0.1:5678/rest/settings")
    settings_payload = settings_response.json()["data"]
    logger.info(
        "n8n settings_mode=%s auth_method=%s show_setup=%s",
        settings_payload["settingsMode"],
        settings_payload["userManagement"]["authenticationMethod"],
        settings_payload["userManagement"]["showSetupOnFirstLoad"],
    )

    assert health_response.status_code == 200
    assert settings_response.status_code == 200
    assert settings_payload["settingsMode"] == "public"
    assert settings_payload["userManagement"]["showSetupOnFirstLoad"] is False


def test_n8n_workflow_api_requires_an_authenticated_owner_session(blackbox_stack) -> None:
    logger.info("Calling the workflow listing API without a session to confirm the current auth boundary")

    response = blackbox_stack.request("GET", "http://127.0.0.1:5678/rest/workflows")
    payload = response.json()
    logger.info("n8n workflows probe returned status=%s payload=%s", response.status_code, payload)

    assert response.status_code == 401
    assert payload["message"] == "Unauthorized"


def test_n8n_authenticated_owner_can_create_activate_invoke_and_cleanup_webhook_workflow(
    blackbox_stack,
) -> None:
    workflow_id = ""
    with _n8n_owner_session(blackbox_stack) as (owner_email, session_cookie):
        workflow_name = f"Blackbox Webhook {uuid4().hex[:10]}"
        webhook_path_suffix = f"bbx-{uuid4().hex[:8]}"
        webhook_message = f"hello-blackbox-{uuid4().hex[:6]}"
        webhook_probe = f"probe-{uuid4().hex[:8]}"

        logger.info(
            "Creating empty n8n workflow as owner email=%s name=%s",
            owner_email,
            workflow_name,
        )
        create_response = _n8n_request(
            blackbox_stack,
            "POST",
            "/rest/workflows",
            session_cookie=session_cookie,
            json_body={
                "name": workflow_name,
                "nodes": [],
                "connections": {},
                "settings": {},
                "pinData": {},
                "meta": None,
            },
        )
        assert create_response.status_code == 200
        create_payload = create_response.json()["data"]
        workflow_id = create_payload["id"]
        version_id = create_payload["versionId"]
        logger.info(
            "Created n8n workflow workflow_id=%s version_id=%s payload=%s",
            workflow_id,
            version_id,
            create_payload,
        )

        try:
            logger.info(
                "Patching workflow_id=%s into a webhook flow webhook_suffix=%s",
                workflow_id,
                webhook_path_suffix,
            )
            patch_response = _n8n_request(
                blackbox_stack,
                "PATCH",
                f"/rest/workflows/{workflow_id}",
                session_cookie=session_cookie,
                json_body={
                    "name": workflow_name,
                    "nodes": [
                        {
                            "parameters": {
                                "httpMethod": "POST",
                                "path": webhook_path_suffix,
                                "responseMode": "lastNode",
                                "options": {},
                            },
                            "id": "Webhook",
                            "name": "Webhook",
                            "type": "n8n-nodes-base.webhook",
                            "typeVersion": 2,
                            "position": [280, 300],
                        },
                        {
                            "parameters": {
                                "keepOnlySet": True,
                                "values": {
                                    "string": [
                                        {
                                            "name": "message",
                                            "value": webhook_message,
                                        }
                                    ]
                                },
                                "options": {},
                            },
                            "id": "Set",
                            "name": "Set",
                            "type": "n8n-nodes-base.set",
                            "typeVersion": 2,
                            "position": [520, 300],
                        },
                    ],
                    "connections": {
                        "Webhook": {
                            "main": [[{"node": "Set", "type": "main", "index": 0}]]
                        }
                    },
                    "settings": {"executionOrder": "v1"},
                    "pinData": {},
                    "meta": None,
                    "versionId": version_id,
                },
            )
            assert patch_response.status_code == 200
            patched_workflow = patch_response.json()["data"]
            logger.info(
                "Patched n8n workflow workflow_id=%s new_version_id=%s",
                workflow_id,
                patched_workflow["versionId"],
            )

            activate_response = _n8n_request(
                blackbox_stack,
                "POST",
                f"/rest/workflows/{workflow_id}/activate",
                session_cookie=session_cookie,
                json_body={"versionId": patched_workflow["versionId"]},
            )
            assert activate_response.status_code == 200
            logger.info(
                "Activated n8n workflow workflow_id=%s trigger_count=%s active=%s",
                workflow_id,
                activate_response.json()["data"]["triggerCount"],
                activate_response.json()["data"]["active"],
            )

            registered_webhook_path = _n8n_workflow_webhook_path(blackbox_stack, workflow_id)
            webhook_url = f"http://127.0.0.1:5678/webhook/{registered_webhook_path}"
            logger.info(
                "Invoking n8n production webhook workflow_id=%s webhook_url=%s probe=%s",
                workflow_id,
                webhook_url,
                webhook_probe,
            )
            webhook_response = blackbox_stack.request(
                "POST",
                webhook_url,
                json_body={"probe": webhook_probe},
            )
            assert webhook_response.status_code == 200
            assert webhook_response.json()["message"] == webhook_message

            executions_response = _n8n_request(
                blackbox_stack,
                "GET",
                "/rest/executions",
                session_cookie=session_cookie,
            )
            assert executions_response.status_code == 200
            executions_payload = executions_response.json()["data"]["results"]
            logger.info(
                "n8n executions list workflow_id=%s count=%s payload=%s",
                workflow_id,
                len(executions_payload),
                executions_payload,
            )
            matching_execution = next(
                execution
                for execution in executions_payload
                if execution["workflowId"] == workflow_id
            )
            assert matching_execution["status"] == "success"

            execution_detail_response = _n8n_request(
                blackbox_stack,
                "GET",
                f"/rest/executions/{matching_execution['id']}",
                session_cookie=session_cookie,
            )
            assert execution_detail_response.status_code == 200
            execution_detail_payload = execution_detail_response.json()["data"]
            logger.info(
                "n8n execution detail workflow_id=%s execution_id=%s payload=%s",
                workflow_id,
                matching_execution["id"],
                execution_detail_payload,
            )

            assert execution_detail_payload["status"] == "success"
            assert execution_detail_payload["workflowId"] == workflow_id
            assert execution_detail_payload["workflowData"]["id"] == workflow_id
            assert webhook_probe in execution_detail_payload["data"]
            assert webhook_message in execution_detail_payload["data"]
        finally:
            if workflow_id:
                _cleanup_n8n_workflow(
                    blackbox_stack,
                    session_cookie=session_cookie,
                    workflow_id=workflow_id,
                )


def test_n8n_authenticated_owner_can_observe_a_failed_webhook_execution_then_patch_the_flow_to_recover(
    blackbox_stack,
) -> None:
    workflow_id = ""
    with _n8n_owner_session(blackbox_stack) as (owner_email, session_cookie):
        workflow_name = f"Blackbox Recover {uuid4().hex[:10]}"
        failing_suffix = f"fail-{uuid4().hex[:8]}"
        recovered_suffix = f"ok-{uuid4().hex[:8]}"
        recovered_message = f"recovered-{uuid4().hex[:8]}"

        logger.info(
            "Creating n8n workflow for failure-and-recovery coverage owner_email=%s name=%s",
            owner_email,
            workflow_name,
        )
        create_response = _n8n_request(
            blackbox_stack,
            "POST",
            "/rest/workflows",
            session_cookie=session_cookie,
            json_body={
                "name": workflow_name,
                "nodes": [],
                "connections": {},
                "settings": {},
                "pinData": {},
                "meta": None,
            },
        )
        assert create_response.status_code == 200
        create_payload = create_response.json()["data"]
        workflow_id = create_payload["id"]
        version_id = create_payload["versionId"]

        try:
            logger.info(
                "Patching workflow_id=%s into a failing Webhook -> HTTP Request flow path=%s",
                workflow_id,
                failing_suffix,
            )
            failing_patch_response = _n8n_request(
                blackbox_stack,
                "PATCH",
                f"/rest/workflows/{workflow_id}",
                session_cookie=session_cookie,
                json_body={
                    "name": workflow_name,
                    "nodes": [
                        {
                            "parameters": {
                                "httpMethod": "POST",
                                "path": failing_suffix,
                                "responseMode": "lastNode",
                                "options": {},
                            },
                            "id": "Webhook",
                            "name": "Webhook",
                            "type": "n8n-nodes-base.webhook",
                            "typeVersion": 2,
                            "position": [280, 300],
                        },
                        {
                            "parameters": {
                                "url": "http://127.0.0.1:9/nope",
                                "options": {},
                            },
                            "id": "HTTPRequest",
                            "name": "HTTP Request",
                            "type": "n8n-nodes-base.httpRequest",
                            "typeVersion": 4.2,
                            "position": [520, 300],
                        },
                    ],
                    "connections": {
                        "Webhook": {
                            "main": [[{"node": "HTTP Request", "type": "main", "index": 0}]]
                        }
                    },
                    "settings": {"executionOrder": "v1"},
                    "pinData": {},
                    "meta": None,
                    "versionId": version_id,
                },
            )
            assert failing_patch_response.status_code == 200
            failing_version_id = failing_patch_response.json()["data"]["versionId"]

            activate_failing_response = _n8n_request(
                blackbox_stack,
                "POST",
                f"/rest/workflows/{workflow_id}/activate",
                session_cookie=session_cookie,
                json_body={"versionId": failing_version_id},
            )
            assert activate_failing_response.status_code == 200

            failing_webhook_path = _n8n_workflow_webhook_path(blackbox_stack, workflow_id)
            failing_response = blackbox_stack.request(
                "POST",
                f"http://127.0.0.1:5678/webhook/{failing_webhook_path}",
                json_body={"probe": "expect-failure"},
            )
            logger.info(
                "n8n failing invocation workflow_id=%s status=%s body=%s",
                workflow_id,
                failing_response.status_code,
                failing_response.text,
            )
            assert failing_response.status_code == 500
            assert "Error in workflow" in failing_response.text

            failing_execution = _wait_for_workflow_execution(
                blackbox_stack,
                session_cookie=session_cookie,
                workflow_id=workflow_id,
                expected_status="error",
            )
            failing_execution_detail_response = _n8n_request(
                blackbox_stack,
                "GET",
                f"/rest/executions/{failing_execution['id']}",
                session_cookie=session_cookie,
            )
            assert failing_execution_detail_response.status_code == 200
            failing_execution_detail = failing_execution_detail_response.json()["data"]
            logger.info(
                "n8n failing execution detail workflow_id=%s execution_id=%s payload=%s",
                workflow_id,
                failing_execution["id"],
                failing_execution_detail,
            )
            assert failing_execution_detail["status"] == "error"
            assert "ECONNREFUSED" in failing_execution_detail["data"]

            deactivate_response = _n8n_request(
                blackbox_stack,
                "POST",
                f"/rest/workflows/{workflow_id}/deactivate",
                session_cookie=session_cookie,
                json_body={"versionId": failing_version_id},
            )
            assert deactivate_response.status_code == 200

            workflow_detail_response = _n8n_request(
                blackbox_stack,
                "GET",
                f"/rest/workflows/{workflow_id}",
                session_cookie=session_cookie,
            )
            assert workflow_detail_response.status_code == 200
            current_version_id = workflow_detail_response.json()["data"]["versionId"]

            logger.info(
                "Re-patching workflow_id=%s into a recovered Webhook -> Set flow path=%s message=%s",
                workflow_id,
                recovered_suffix,
                recovered_message,
            )
            recovered_patch_response = _n8n_request(
                blackbox_stack,
                "PATCH",
                f"/rest/workflows/{workflow_id}",
                session_cookie=session_cookie,
                json_body={
                    "name": workflow_name,
                    "nodes": [
                        {
                            "parameters": {
                                "httpMethod": "POST",
                                "path": recovered_suffix,
                                "responseMode": "lastNode",
                                "options": {},
                            },
                            "id": "Webhook",
                            "name": "Webhook",
                            "type": "n8n-nodes-base.webhook",
                            "typeVersion": 2,
                            "position": [280, 300],
                        },
                        {
                            "parameters": {
                                "keepOnlySet": True,
                                "values": {
                                    "string": [
                                        {
                                            "name": "message",
                                            "value": recovered_message,
                                        }
                                    ]
                                },
                                "options": {},
                            },
                            "id": "Set",
                            "name": "Set",
                            "type": "n8n-nodes-base.set",
                            "typeVersion": 2,
                            "position": [520, 300],
                        },
                    ],
                    "connections": {
                        "Webhook": {
                            "main": [[{"node": "Set", "type": "main", "index": 0}]]
                        }
                    },
                    "settings": {"executionOrder": "v1"},
                    "pinData": {},
                    "meta": None,
                    "versionId": current_version_id,
                },
            )
            assert recovered_patch_response.status_code == 200
            recovered_version_id = recovered_patch_response.json()["data"]["versionId"]

            reactivate_response = _n8n_request(
                blackbox_stack,
                "POST",
                f"/rest/workflows/{workflow_id}/activate",
                session_cookie=session_cookie,
                json_body={"versionId": recovered_version_id},
            )
            assert reactivate_response.status_code == 200

            recovered_webhook_path = _n8n_workflow_webhook_path(blackbox_stack, workflow_id)
            recovered_response = blackbox_stack.request(
                "POST",
                f"http://127.0.0.1:5678/webhook/{recovered_webhook_path}",
                json_body={"probe": "expect-success"},
            )
            logger.info(
                "n8n recovered invocation workflow_id=%s status=%s body=%s",
                workflow_id,
                recovered_response.status_code,
                recovered_response.text,
            )
            assert recovered_response.status_code == 200
            assert recovered_response.json()["message"] == recovered_message

            recovered_execution = _wait_for_workflow_execution(
                blackbox_stack,
                session_cookie=session_cookie,
                workflow_id=workflow_id,
                expected_status="success",
            )
            recovered_execution_detail_response = _n8n_request(
                blackbox_stack,
                "GET",
                f"/rest/executions/{recovered_execution['id']}",
                session_cookie=session_cookie,
            )
            assert recovered_execution_detail_response.status_code == 200
            recovered_execution_detail = recovered_execution_detail_response.json()["data"]
            logger.info(
                "n8n recovered execution detail workflow_id=%s execution_id=%s payload=%s",
                workflow_id,
                recovered_execution["id"],
                recovered_execution_detail,
            )
            assert recovered_execution_detail["status"] == "success"
            assert recovered_message in recovered_execution_detail["data"]
        finally:
            if workflow_id:
                _cleanup_n8n_workflow(
                    blackbox_stack,
                    session_cookie=session_cookie,
                    workflow_id=workflow_id,
                )


def test_n8n_schedule_trigger_activates_and_emits_multiple_live_executions_without_manual_webhook_input(
    blackbox_stack,
) -> None:
    workflow_id = ""
    with _n8n_owner_session(blackbox_stack) as (owner_email, session_cookie):
        workflow_name = f"Blackbox Schedule {uuid4().hex[:10]}"
        scheduled_message = f"scheduled-{uuid4().hex[:8]}"

        logger.info(
            "Creating n8n schedule-trigger workflow for autonomous timer coverage owner_email=%s name=%s",
            owner_email,
            workflow_name,
        )
        create_response = _n8n_request(
            blackbox_stack,
            "POST",
            "/rest/workflows",
            session_cookie=session_cookie,
            json_body={
                "name": workflow_name,
                "nodes": [],
                "connections": {},
                "settings": {},
                "pinData": {},
                "meta": None,
            },
        )
        assert create_response.status_code == 200
        create_payload = create_response.json()["data"]
        workflow_id = create_payload["id"]
        version_id = create_payload["versionId"]

        try:
            logger.info(
                "Patching workflow_id=%s into a Schedule Trigger -> Set flow that should fire every 3 seconds",
                workflow_id,
            )
            patch_response = _n8n_request(
                blackbox_stack,
                "PATCH",
                f"/rest/workflows/{workflow_id}",
                session_cookie=session_cookie,
                json_body={
                    "name": workflow_name,
                    "nodes": [
                        {
                            "parameters": {
                                "rule": {
                                    "interval": [
                                        {
                                            "field": "seconds",
                                            "secondsInterval": 3,
                                        }
                                    ]
                                }
                            },
                            "id": "Schedule Trigger",
                            "name": "Schedule Trigger",
                            "type": "n8n-nodes-base.scheduleTrigger",
                            "typeVersion": 1.3,
                            "position": [280, 300],
                        },
                        {
                            "parameters": {
                                "keepOnlySet": True,
                                "values": {
                                    "string": [
                                        {
                                            "name": "message",
                                            "value": scheduled_message,
                                        }
                                    ]
                                },
                                "options": {},
                            },
                            "id": "Set",
                            "name": "Set",
                            "type": "n8n-nodes-base.set",
                            "typeVersion": 2,
                            "position": [520, 300],
                        },
                    ],
                    "connections": {
                        "Schedule Trigger": {
                            "main": [[{"node": "Set", "type": "main", "index": 0}]]
                        }
                    },
                    "settings": {"executionOrder": "v1"},
                    "pinData": {},
                    "meta": None,
                    "versionId": version_id,
                },
            )
            assert patch_response.status_code == 200
            patched_workflow = patch_response.json()["data"]
            logger.info(
                "Patched n8n schedule workflow workflow_id=%s version_id=%s",
                workflow_id,
                patched_workflow["versionId"],
            )

            activate_response = _n8n_request(
                blackbox_stack,
                "POST",
                f"/rest/workflows/{workflow_id}/activate",
                session_cookie=session_cookie,
                json_body={"versionId": patched_workflow["versionId"]},
            )
            assert activate_response.status_code == 200
            activate_payload = activate_response.json()["data"]
            logger.info(
                "Activated n8n schedule workflow workflow_id=%s trigger_count=%s active=%s",
                workflow_id,
                activate_payload["triggerCount"],
                activate_payload["active"],
            )
            assert activate_payload["active"] is True

            successful_executions = _wait_for_workflow_execution_count(
                blackbox_stack,
                session_cookie=session_cookie,
                workflow_id=workflow_id,
                expected_minimum_count=2,
                expected_status="success",
                timeout_seconds=45.0,
            )
            latest_execution = successful_executions[0]
            execution_detail_response = _n8n_request(
                blackbox_stack,
                "GET",
                f"/rest/executions/{latest_execution['id']}",
                session_cookie=session_cookie,
            )
            assert execution_detail_response.status_code == 200
            execution_detail_payload = execution_detail_response.json()["data"]
            logger.info(
                "n8n schedule execution detail workflow_id=%s execution_id=%s payload=%s",
                workflow_id,
                latest_execution["id"],
                execution_detail_payload,
            )

            assert len(successful_executions) >= 2
            assert execution_detail_payload["status"] == "success"
            assert execution_detail_payload["workflowId"] == workflow_id
            assert execution_detail_payload["workflowData"]["id"] == workflow_id
            assert scheduled_message in execution_detail_payload["data"]
        finally:
            if workflow_id:
                _cleanup_n8n_workflow(
                    blackbox_stack,
                    session_cookie=session_cookie,
                    workflow_id=workflow_id,
                )
