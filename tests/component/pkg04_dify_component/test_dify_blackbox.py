import base64
import binascii
import hashlib
import json
import logging
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from tests.fixtures.blackbox import _psql_admin


logger = logging.getLogger("tests.dify_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra, pytest.mark.infra_focus]

DIFY_API_CONTAINER = "echothink-dify-api-1"
DIFY_API_BASE_URL = "http://localhost:5001"
DIFY_TEST_EMAIL = "worlesenric@gmail.com"
DIFY_TEST_PASSWORD = "Blackbox1234"
DIFY_OPENAI_PLUGIN_IDENTIFIER = (
    "langgenius/openai:0.2.5@373362a028986aae53a7baf73a7f11991ba3c22c69eaf97d6cde048cfd4a9f98"
)
DIFY_MATHS_PLUGIN_MARKETPLACE_IDENTIFIER = (
    "langgenius/maths:0.0.3@672d22e7aca6f346bf6bf9c5d31e2ce4634d295f61b6aa1f5ee2632f4ed3fdb0"
)
DIFY_MATHS_PLUGIN_ID = "langgenius/maths"
DIFY_MATHS_TOOL_PROVIDER_ID = "langgenius/maths/maths"
DIFY_MATHS_TOOL_NAME = "eval_expression"
DIFY_PLUGIN_DAEMON_CONTAINER = "echothink-dify-plugin-daemon-1"


@dataclass(slots=True)
class _DifyConsoleSession:
    cookies: dict[str, str]

    @property
    def csrf_token(self) -> str:
        return self.cookies["__Host-csrf_token"]

    def headers(self, extra_headers: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Cookie": "; ".join(f"{name}={value}" for name, value in self.cookies.items()),
            "X-CSRF-Token": self.csrf_token,
        }
        headers.update(extra_headers or {})
        return headers


def _parse_dify_sse_events(response_body: str) -> list[dict]:
    events: list[dict] = []
    for raw_line in response_body.splitlines():
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            events.append(json.loads(payload))
        except json.JSONDecodeError:
            logger.info("Skipping non-JSON Dify SSE payload line=%s", payload)
    return events


def _dify_password_hash_components(password: str) -> tuple[str, str]:
    salt = hashlib.sha256(f"dify-blackbox:{password}".encode("utf-8")).digest()[:16]
    password_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 10000)
    return (
        base64.b64encode(binascii.hexlify(password_hash)).decode("ascii"),
        base64.b64encode(salt).decode("ascii"),
    )


def _dify_reset_console_password(blackbox_stack, *, email: str, password: str) -> None:
    password_hash_base64, salt_base64 = _dify_password_hash_components(password)
    logger.info(
        "Resetting Dify console password for email=%s with deterministic blackbox test credentials",
        email,
    )
    _psql_admin(
        blackbox_stack.env_values,
        db_name="dify",
        sql=f"""
UPDATE accounts
SET
    password = '{password_hash_base64}',
    password_salt = '{salt_base64}',
    status = 'active',
    updated_at = now()
WHERE email = '{email}';
""",
    )


def _dify_container_http(
    blackbox_stack,
    *,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    json_body=None,
    timeout_seconds: float = 120.0,
) -> tuple[int, list[list[str]], str]:
    payload = base64.b64encode(
        json.dumps(
            {
                "method": method,
                "url": f"{DIFY_API_BASE_URL}{path}",
                "headers": headers or {},
                "json_body": json_body,
            }
        ).encode("utf-8")
    ).decode("ascii")
    command = f"""python - <<'PY'
import base64
import json
import urllib.error
import urllib.request

payload = json.loads(base64.b64decode("{payload}"))
request = urllib.request.Request(payload["url"], method=payload["method"])
for key, value in payload["headers"].items():
    request.add_header(key, value)

body = payload["json_body"]
data = None
if body is not None:
    data = json.dumps(body).encode("utf-8")
    request.add_header("Content-Type", "application/json")

try:
    with urllib.request.urlopen(request, data=data) as response:
        print(
            json.dumps(
                {{
                    "status": response.status,
                    "headers": list(response.getheaders()),
                    "body": response.read().decode("utf-8"),
                }}
            )
        )
except urllib.error.HTTPError as exc:
    print(
        json.dumps(
            {{
                "status": exc.code,
                "headers": list(exc.headers.items()),
                "body": exc.read().decode("utf-8"),
            }}
        )
    )
PY"""
    completed = blackbox_stack.docker_exec(
        DIFY_API_CONTAINER,
        command,
        shell="/bin/sh",
        timeout_seconds=timeout_seconds,
    )
    response_payload = json.loads(completed.stdout.strip())
    return (
        int(response_payload["status"]),
        response_payload["headers"],
        response_payload["body"],
    )


def _dify_container_http_json(
    blackbox_stack,
    *,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    json_body=None,
    timeout_seconds: float = 120.0,
):
    status_code, response_headers, response_body = _dify_container_http(
        blackbox_stack,
        method=method,
        path=path,
        headers=headers,
        json_body=json_body,
        timeout_seconds=timeout_seconds,
    )
    return status_code, response_headers, json.loads(response_body)


def _dify_login(blackbox_stack) -> _DifyConsoleSession:
    _dify_reset_console_password(
        blackbox_stack,
        email=DIFY_TEST_EMAIL,
        password=DIFY_TEST_PASSWORD,
    )
    logger.info("Logging into the Dify console from inside the API container email=%s", DIFY_TEST_EMAIL)
    status_code, response_headers, payload = _dify_container_http_json(
        blackbox_stack,
        method="POST",
        path="/console/api/login",
        json_body={
            "email": DIFY_TEST_EMAIL,
            "password": base64.b64encode(DIFY_TEST_PASSWORD.encode("utf-8")).decode("ascii"),
            "remember_me": True,
        },
    )
    cookies: dict[str, str] = {}
    for header_name, header_value in response_headers:
        if header_name.lower() != "set-cookie":
            continue
        cookie_pair = header_value.split(";", 1)[0].strip()
        if "=" not in cookie_pair:
            continue
        name, value = cookie_pair.split("=", 1)
        cookies[name] = value

    logger.info(
        "Dify login status=%s result=%s cookie_names=%s",
        status_code,
        payload["result"],
        sorted(cookies),
    )
    assert status_code == 200
    assert payload["result"] == "success"
    assert "__Host-access_token" in cookies
    assert "__Host-refresh_token" in cookies
    assert "__Host-csrf_token" in cookies
    return _DifyConsoleSession(cookies=cookies)


def _configure_dify_openai_provider_for_litellm(blackbox_stack, session: _DifyConsoleSession) -> None:
    logger.info(
        "Configuring Dify OpenAI provider credentials to point at local LiteLLM "
        "so chat apps and knowledge indexing can execute against the live routed model backend"
    )
    configs = (
        ("llm", "gpt-4o-mini"),
        ("text-embedding", "text-embedding-3-small"),
    )
    for model_type, model_name in configs:
        status_code, _, payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path="/console/api/workspaces/current/model-providers/langgenius/openai/openai/credentials",
            headers=session.headers(),
            json_body={
                "credentials": {
                    "openai_api_base": "http://litellm:4000",
                    "openai_api_key": blackbox_stack.env("LITELLM_MASTER_KEY"),
                },
                "load_balancing_configs": [],
                "model": model_name,
                "model_type": model_type,
            },
        )
        logger.info(
            "Dify provider credential configuration model_type=%s model=%s status=%s body=%s",
            model_type,
            model_name,
            status_code,
            payload,
        )
        assert status_code == 201
        assert payload["result"] == "success"


def _install_dify_marketplace_plugin(
    blackbox_stack,
    session: _DifyConsoleSession,
    *,
    plugin_unique_identifier: str,
) -> dict:
    logger.info(
        "Installing Dify marketplace plugin plugin_unique_identifier=%s",
        plugin_unique_identifier,
    )
    install_status, _, install_payload = _dify_container_http_json(
        blackbox_stack,
        method="POST",
        path="/console/api/workspaces/current/plugin/install/marketplace",
        headers=session.headers(),
        json_body={"plugin_unique_identifiers": [plugin_unique_identifier]},
    )
    logger.info(
        "Dify marketplace plugin install status=%s payload=%s",
        install_status,
        install_payload,
    )
    assert install_status == 200
    return install_payload


def _wait_for_dify_plugin_and_tool_provider(
    blackbox_stack,
    session: _DifyConsoleSession,
    *,
    plugin_id: str,
    provider_id: str,
    timeout_seconds: float = 90.0,
) -> tuple[dict, dict]:
    deadline = time.time() + timeout_seconds
    latest_plugins_payload: dict = {}
    latest_providers_payload: list[dict] = []

    while time.time() < deadline:
        plugins_status, _, latest_plugins_payload = _dify_container_http_json(
            blackbox_stack,
            method="GET",
            path="/console/api/workspaces/current/plugin/list?page=1&page_size=100",
            headers=session.headers(),
        )
        providers_status, _, latest_providers_payload = _dify_container_http_json(
            blackbox_stack,
            method="GET",
            path="/console/api/workspaces/current/tool-providers",
            headers=session.headers(),
        )
        assert plugins_status == 200
        assert providers_status == 200

        installed_plugin = next(
            (
                plugin
                for plugin in latest_plugins_payload.get("plugins", [])
                if plugin.get("plugin_id") == plugin_id
            ),
            None,
        )
        tool_provider = next(
            (
                provider
                for provider in latest_providers_payload
                if provider.get("id") == provider_id and provider.get("plugin_id") == plugin_id
            ),
            None,
        )
        logger.info(
            "Polling Dify plugin/tool-provider plugin_id=%s provider_id=%s installed_plugin=%s tool_provider=%s",
            plugin_id,
            provider_id,
            installed_plugin,
            tool_provider,
        )
        if installed_plugin is not None and tool_provider is not None:
            return installed_plugin, tool_provider
        time.sleep(2)

    raise AssertionError(
        f"Dify marketplace plugin {plugin_id} with provider {provider_id} never became available. "
        f"latest_plugins={latest_plugins_payload} latest_providers={latest_providers_payload}"
    )


def _ensure_dify_maths_tool_plugin_ready(
    blackbox_stack,
    session: _DifyConsoleSession,
) -> tuple[dict, dict]:
    _install_dify_marketplace_plugin(
        blackbox_stack,
        session,
        plugin_unique_identifier=DIFY_MATHS_PLUGIN_MARKETPLACE_IDENTIFIER,
    )
    return _wait_for_dify_plugin_and_tool_provider(
        blackbox_stack,
        session,
        plugin_id=DIFY_MATHS_PLUGIN_ID,
        provider_id=DIFY_MATHS_TOOL_PROVIDER_ID,
    )


def _docker_logs_since(*, container_name: str, since: str) -> str:
    completed = subprocess.run(
        ["docker", "logs", "--since", since, container_name],
        capture_output=True,
        check=True,
        text=True,
    )
    return "\n".join(part for part in (completed.stdout, completed.stderr) if part)


def _wait_for_dify_plugin_daemon_log_markers(
    *,
    since: str,
    required_markers: list[str],
    timeout_seconds: float = 60.0,
) -> str:
    deadline = time.time() + timeout_seconds
    latest_logs = ""
    while time.time() < deadline:
        latest_logs = _docker_logs_since(
            container_name=DIFY_PLUGIN_DAEMON_CONTAINER,
            since=since,
        )
        logger.info(
            "Polling Dify plugin-daemon logs since=%s required_markers=%s log_tail=%s",
            since,
            required_markers,
            latest_logs[-1500:],
        )
        if all(marker in latest_logs for marker in required_markers):
            return latest_logs
        time.sleep(2)

    raise AssertionError(
        f"Dify plugin-daemon logs never contained markers={required_markers}; latest_logs={latest_logs}"
    )


def _create_dify_app(
    blackbox_stack,
    session: _DifyConsoleSession,
    *,
    name_prefix: str,
    mode: str,
) -> dict:
    app_name = f"{name_prefix}-{uuid4().hex[:8]}"
    logger.info("Creating Dify app app_name=%s mode=%s", app_name, mode)
    status_code, _, payload = _dify_container_http_json(
        blackbox_stack,
        method="POST",
        path="/console/api/apps",
        headers=session.headers(),
        json_body={
            "name": app_name,
            "description": "live blackbox app",
            "mode": mode,
        },
    )
    logger.info(
        "Dify create app status=%s mode=%s app_id=%s model_provider=%s model_name=%s",
        status_code,
        mode,
        payload.get("id"),
        payload.get("model_config", {}).get("model", {}).get("provider"),
        payload.get("model_config", {}).get("model", {}).get("name"),
    )
    assert status_code == 201
    return payload


def _create_dify_chat_app(blackbox_stack, session: _DifyConsoleSession, *, name_prefix: str) -> dict:
    return _create_dify_app(
        blackbox_stack,
        session,
        name_prefix=name_prefix,
        mode="chat",
    )


def _create_dify_agent_chat_app(blackbox_stack, session: _DifyConsoleSession, *, name_prefix: str) -> dict:
    return _create_dify_app(
        blackbox_stack,
        session,
        name_prefix=name_prefix,
        mode="agent-chat",
    )


def _delete_dify_app(blackbox_stack, session: _DifyConsoleSession, *, app_id: str) -> None:
    logger.info("Deleting Dify app app_id=%s to keep blackbox state tidy", app_id)
    status_code, _, response_body = _dify_container_http(
        blackbox_stack,
        method="DELETE",
        path=f"/console/api/apps/{app_id}",
        headers=session.headers(),
    )
    logger.info("Dify delete app status=%s body=%s", status_code, response_body)
    assert status_code == 204


def _create_dify_dataset(
    blackbox_stack,
    session: _DifyConsoleSession,
    *,
    name_prefix: str,
    indexing_technique: str = "high_quality",
) -> dict:
    dataset_name = f"{name_prefix}-{uuid4().hex[:8]}"
    logger.info("Creating Dify dataset dataset_name=%s", dataset_name)
    status_code, _, payload = _dify_container_http_json(
        blackbox_stack,
        method="POST",
        path="/console/api/datasets",
        headers=session.headers(),
        json_body={
            "name": dataset_name,
            "description": "live blackbox dataset",
            "indexing_technique": indexing_technique,
            "permission": "only_me",
            "provider": "vendor",
        },
        timeout_seconds=120.0,
    )
    logger.info(
        "Dify create dataset status=%s dataset_id=%s embedding_model=%s provider=%s",
        status_code,
        payload.get("id"),
        payload.get("embedding_model"),
        payload.get("embedding_model_provider"),
    )
    assert status_code == 201
    return payload


def _delete_dify_dataset(blackbox_stack, session: _DifyConsoleSession, *, dataset_id: str) -> None:
    logger.info("Deleting Dify dataset dataset_id=%s", dataset_id)
    status_code, _, response_body = _dify_container_http(
        blackbox_stack,
        method="DELETE",
        path=f"/console/api/datasets/{dataset_id}",
        headers=session.headers(),
    )
    logger.info("Dify delete dataset status=%s body=%s", status_code, response_body)
    assert status_code == 204


def _delete_dify_tenant_dataset_api_key(
    blackbox_stack, session: _DifyConsoleSession, *, api_key_id: str
) -> None:
    logger.info("Deleting Dify tenant dataset API key api_key_id=%s", api_key_id)
    status_code, _, response_body = _dify_container_http(
        blackbox_stack,
        method="DELETE",
        path=f"/console/api/datasets/api-keys/{api_key_id}",
        headers=session.headers(),
    )
    logger.info("Dify delete dataset api key status=%s body=%s", status_code, response_body)
    assert status_code == 204


def _query_single_csv_value(blackbox_stack, *, db_name: str, sql: str) -> str:
    output = _psql_admin(blackbox_stack.env_values, db_name=db_name, sql=sql).strip()
    return output.splitlines()[-1].strip() if output else ""


def _create_or_reuse_dify_dataset_api_key_via_db(
    blackbox_stack, *, dataset_id: str
) -> tuple[dict[str, str], bool]:
    logger.info(
        "Resolving a Dify dataset API key through the live PostgreSQL backing store "
        "for dataset_id=%s because the upstream dataset API-key creation endpoints are broken",
        dataset_id,
    )
    tenant_id = _query_single_csv_value(
        blackbox_stack,
        db_name="dify",
        sql=f"""
COPY (
    SELECT tenant_id::text
    FROM datasets
    WHERE id = '{dataset_id}'
    LIMIT 1
) TO STDOUT;
""",
    )
    assert tenant_id, f"Failed to resolve tenant_id for Dify dataset {dataset_id}"

    existing_row = _query_single_csv_value(
        blackbox_stack,
        db_name="dify",
        sql=f"""
COPY (
    SELECT id::text || ',' || token
    FROM api_tokens
    WHERE tenant_id = '{tenant_id}'::uuid
      AND type = 'dataset'
    ORDER BY created_at ASC
    LIMIT 1
) TO STDOUT;
""",
    )
    if existing_row:
        api_key_id, token = existing_row.split(",", 1)
        logger.info(
            "Reusing existing Dify dataset token from DB tenant_id=%s api_key_id=%s token_prefix=%s",
            tenant_id,
            api_key_id,
            token[:18],
        )
        return {"id": api_key_id, "token": token, "type": "dataset"}, False

    token = f"dataset-{uuid4().hex[:24]}"
    inserted_row = _query_single_csv_value(
        blackbox_stack,
        db_name="dify",
        sql=f"""
COPY (
    WITH inserted AS (
        INSERT INTO api_tokens (tenant_id, type, token)
        VALUES ('{tenant_id}'::uuid, 'dataset', '{token}')
        RETURNING id::text, token
    )
    SELECT id || ',' || token
    FROM inserted
) TO STDOUT;
""",
    )
    assert inserted_row, f"Failed to create Dify dataset API key for tenant {tenant_id}"
    api_key_id, created_token = inserted_row.split(",", 1)
    logger.info(
        "Inserted Dify dataset token directly into DB tenant_id=%s api_key_id=%s token_prefix=%s",
        tenant_id,
        api_key_id,
        created_token[:18],
    )
    return {"id": api_key_id, "token": created_token, "type": "dataset"}, True


def _delete_dify_dataset_api_key_via_db(blackbox_stack, *, api_key_id: str) -> None:
    logger.info("Deleting Dify dataset API key directly from DB api_key_id=%s", api_key_id)
    _psql_admin(
        blackbox_stack.env_values,
        db_name="dify",
        sql=f"""
DELETE FROM api_tokens
WHERE id = '{api_key_id}'::uuid;
""",
    )


def _create_dify_dataset_api_key(
    blackbox_stack, session: _DifyConsoleSession, *, dataset_id: str
) -> tuple[dict, bool]:
    logger.info(
        "Preparing a Dify dataset API key for dataset_id=%s service API coverage "
        "using the tenant-scoped dataset token flow supported by the live Dify image",
        dataset_id,
    )
    status_code, _, payload = _dify_container_http_json(
        blackbox_stack,
        method="POST",
        path="/console/api/datasets/api-keys",
        headers=session.headers(),
        json_body={},
    )
    logger.info(
        "Dify create dataset api key status=%s api_key_id=%s token_prefix=%s",
        status_code,
        payload.get("id"),
        payload.get("token", "")[:18],
    )
    if status_code == 200 and payload.get("id") and payload.get("token"):
        return payload, True

    logger.info(
        "Falling back to DB-backed dataset token provisioning because the live Dify "
        "dataset API-key endpoint returned status=%s payload=%s",
        status_code,
        payload,
    )
    return _create_or_reuse_dify_dataset_api_key_via_db(
        blackbox_stack,
        dataset_id=dataset_id,
    )


def _patch_dify_dataset_for_full_text_hit_testing(
    blackbox_stack,
    session: _DifyConsoleSession,
    *,
    dataset_id: str,
) -> dict:
    status_code, _, payload = _dify_container_http_json(
        blackbox_stack,
        method="PATCH",
        path=f"/console/api/datasets/{dataset_id}",
        headers=session.headers(),
        json_body={
            "retrieval_model": {
                "search_method": "full_text_search",
                "reranking_enable": False,
                "top_k": 5,
                "score_threshold_enabled": False,
            }
        },
        timeout_seconds=120.0,
    )
    logger.info(
        "Dify dataset retrieval patch status=%s dataset_id=%s payload=%s",
        status_code,
        dataset_id,
        payload,
    )
    assert status_code == 200
    return payload


def _dify_container_http_multipart_json(
    blackbox_stack,
    *,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    form_fields: dict[str, str] | None = None,
    file_name: str,
    file_content: bytes,
    content_type: str,
    timeout_seconds: float = 180.0,
):
    request_payload = base64.b64encode(
        json.dumps(
            {
                "method": method,
                "url": f"{DIFY_API_BASE_URL}{path}",
                "headers": headers or {},
                "form_fields": form_fields or {},
                "file_name": file_name,
                "content_type": content_type,
                "timeout_seconds": timeout_seconds,
            }
        ).encode("utf-8")
    ).decode("ascii")
    file_payload = base64.b64encode(file_content).decode("ascii")
    command = f"""python - <<'PY'
import base64
import json
import urllib.error
import urllib.request
from uuid import uuid4

payload = json.loads(base64.b64decode("{request_payload}"))
file_bytes = base64.b64decode("{file_payload}")
boundary = f"----dify-blackbox-{{uuid4().hex}}"
body = bytearray()

for name, value in payload["form_fields"].items():
    body.extend(f"--{{boundary}}\\r\\n".encode("utf-8"))
    body.extend(f'Content-Disposition: form-data; name="{{name}}"\\r\\n\\r\\n'.encode("utf-8"))
    body.extend(str(value).encode("utf-8"))
    body.extend(b"\\r\\n")

body.extend(f"--{{boundary}}\\r\\n".encode("utf-8"))
body.extend(
    (
        f'Content-Disposition: form-data; name="file"; filename="{{payload["file_name"]}}"\\r\\n'
        f'Content-Type: {{payload["content_type"]}}\\r\\n\\r\\n'
    ).encode("utf-8")
)
body.extend(file_bytes)
body.extend(b"\\r\\n")
body.extend(f"--{{boundary}}--\\r\\n".encode("utf-8"))

request = urllib.request.Request(payload["url"], method=payload["method"])
for key, value in payload["headers"].items():
    request.add_header(key, value)
request.add_header("Content-Type", f"multipart/form-data; boundary={{boundary}}")

try:
    with urllib.request.urlopen(request, data=bytes(body), timeout=payload["timeout_seconds"]) as response:
        print(
            json.dumps(
                {{
                    "status": response.status,
                    "headers": list(response.getheaders()),
                    "body": response.read().decode("utf-8"),
                }}
            )
        )
except urllib.error.HTTPError as exc:
    print(
        json.dumps(
            {{
                "status": exc.code,
                "headers": list(exc.headers.items()),
                "body": exc.read().decode("utf-8"),
            }}
        )
    )
PY"""
    completed = blackbox_stack.docker_exec(
        DIFY_API_CONTAINER,
        command,
        shell="/bin/sh",
        timeout_seconds=timeout_seconds,
    )
    response_payload = json.loads(completed.stdout.strip())
    return (
        int(response_payload["status"]),
        response_payload["headers"],
        json.loads(response_payload["body"]),
    )


def _wait_for_dify_document_indexing_completion(
    blackbox_stack,
    session: _DifyConsoleSession,
    *,
    dataset_id: str,
    document_id: str,
    timeout_seconds: float = 240.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_document: dict = {}

    while time.time() < deadline:
        status_code, _, payload = _dify_container_http_json(
            blackbox_stack,
            method="GET",
            path=f"/console/api/datasets/{dataset_id}/documents?page=1&limit=20&fetch=true",
            headers=session.headers(),
            timeout_seconds=120.0,
        )
        assert status_code == 200
        latest_document = next(
            (document for document in payload.get("data", []) if document.get("id") == document_id),
            {},
        )
        logger.info(
            "Polled Dify document indexing dataset_id=%s document_id=%s indexing_status=%s display_status=%s completed_segments=%s total_segments=%s",
            dataset_id,
            document_id,
            latest_document.get("indexing_status"),
            latest_document.get("display_status"),
            latest_document.get("completed_segments"),
            latest_document.get("total_segments"),
        )
        if latest_document.get("indexing_status") == "completed":
            return latest_document
        time.sleep(2)

    raise AssertionError(
        f"Dify document {document_id} in dataset {dataset_id} never finished indexing; latest={latest_document}"
    )


def _list_dify_service_documents(
    blackbox_stack,
    *,
    dataset_id: str,
    dataset_api_key: str,
) -> dict:
    status_code, _, payload = _dify_container_http_json(
        blackbox_stack,
        method="GET",
        path=f"/v1/datasets/{dataset_id}/documents?page=1&limit=50",
        headers={"Authorization": f"Bearer {dataset_api_key}"},
        timeout_seconds=120.0,
    )
    logger.info(
        "Dify service document list status=%s dataset_id=%s ids=%s",
        status_code,
        dataset_id,
        [document.get("id") for document in payload.get("data", [])],
    )
    assert status_code == 200
    return payload


def _wait_for_dify_service_document_membership(
    blackbox_stack,
    *,
    dataset_id: str,
    dataset_api_key: str,
    present_ids: set[str] | None = None,
    absent_ids: set[str] | None = None,
    timeout_seconds: float = 120.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}
    required_present = present_ids or set()
    required_absent = absent_ids or set()

    while time.time() < deadline:
        latest_payload = _list_dify_service_documents(
            blackbox_stack,
            dataset_id=dataset_id,
            dataset_api_key=dataset_api_key,
        )
        current_ids = {
            str(document.get("id"))
            for document in latest_payload.get("data", [])
            if document.get("id")
        }
        logger.info(
            "Polled Dify service documents dataset_id=%s current_ids=%s required_present=%s required_absent=%s",
            dataset_id,
            sorted(current_ids),
            sorted(required_present),
            sorted(required_absent),
        )
        if required_present.issubset(current_ids) and required_absent.isdisjoint(current_ids):
            return latest_payload
        time.sleep(2)

    raise AssertionError(
        f"Dify service document membership check failed dataset_id={dataset_id} "
        f"present={sorted(required_present)} absent={sorted(required_absent)} latest={latest_payload}"
    )


def test_dify_api_reports_healthy_and_finished_setup(blackbox_stack) -> None:
    logger.info("Calling Dify API health and setup endpoints from inside the API container")

    health_status, health_payload = blackbox_stack.docker_python_http_json(
        DIFY_API_CONTAINER,
        f"{DIFY_API_BASE_URL}/health",
    )
    setup_status, setup_payload = blackbox_stack.docker_python_http_json(
        DIFY_API_CONTAINER,
        f"{DIFY_API_BASE_URL}/console/api/setup",
    )
    logger.info(
        "Dify health status=%s version=%s setup_step=%s",
        health_status,
        health_payload["version"],
        setup_payload["step"],
    )

    assert health_status == 200
    assert health_payload["status"] == "ok"
    assert setup_status == 200
    assert setup_payload["step"] == "finished"


def test_dify_console_features_are_visible_but_app_list_requires_auth(blackbox_stack) -> None:
    logger.info("Reading Dify console feature flags and then probing the protected apps list")

    features_status, features_payload = blackbox_stack.docker_python_http_json(
        DIFY_API_CONTAINER,
        f"{DIFY_API_BASE_URL}/console/api/system-features",
    )
    apps_status, apps_payload = blackbox_stack.docker_python_http_json(
        DIFY_API_CONTAINER,
        f"{DIFY_API_BASE_URL}/console/api/apps",
    )
    logger.info(
        "Dify features marketplace=%s email_password_login=%s apps_status=%s apps_code=%s",
        features_payload["enable_marketplace"],
        features_payload["enable_email_password_login"],
        apps_status,
        apps_payload["code"],
    )

    assert features_status == 200
    assert features_payload["enable_marketplace"] is True
    assert features_payload["enable_email_password_login"] is True
    assert apps_status == 401
    assert apps_payload["code"] == "unauthorized"


def test_dify_console_login_and_chat_app_crud_live_roundtrip(blackbox_stack) -> None:
    session = _dify_login(blackbox_stack)
    created_app: dict | None = None

    try:
        created_app = _create_dify_chat_app(
            blackbox_stack,
            session,
            name_prefix="blackbox-chat-app",
        )
        app_id = created_app["id"]

        get_status, _, get_payload = _dify_container_http_json(
            blackbox_stack,
            method="GET",
            path=f"/console/api/apps/{app_id}",
            headers=session.headers(),
        )
        logger.info(
            "Dify get app status=%s app_id=%s name=%s mode=%s",
            get_status,
            get_payload["id"],
            get_payload["name"],
            get_payload["mode"],
        )
        assert get_status == 200
        assert get_payload["id"] == app_id

        updated_name = f"{created_app['name']}-updated"
        update_status, _, update_payload = _dify_container_http_json(
            blackbox_stack,
            method="PUT",
            path=f"/console/api/apps/{app_id}",
            headers=session.headers(),
            json_body={
                "name": updated_name,
                "description": "updated by live blackbox coverage",
            },
        )
        logger.info(
            "Dify update app status=%s app_id=%s name=%s description=%s",
            update_status,
            update_payload["id"],
            update_payload["name"],
            update_payload["description"],
        )
        assert update_status == 200
        assert update_payload["name"] == updated_name
        assert update_payload["description"] == "updated by live blackbox coverage"
    finally:
        if created_app is not None:
            _delete_dify_app(blackbox_stack, session, app_id=created_app["id"])


def test_dify_plugin_install_and_openai_provider_credentials_can_be_configured_live(blackbox_stack) -> None:
    session = _dify_login(blackbox_stack)
    logger.info(
        "Installing the marketplace OpenAI plugin in Dify and confirming it shows up in the live plugin catalog"
    )

    install_status, _, install_payload = _dify_container_http_json(
        blackbox_stack,
        method="POST",
        path="/console/api/workspaces/current/plugin/install/marketplace",
        headers=session.headers(),
        json_body={"plugin_unique_identifiers": [DIFY_OPENAI_PLUGIN_IDENTIFIER]},
    )
    logger.info(
        "Dify marketplace install status=%s payload=%s",
        install_status,
        install_payload,
    )
    assert install_status == 200
    assert install_payload["all_installed"] is True

    list_status, _, plugin_list_payload = _dify_container_http_json(
        blackbox_stack,
        method="GET",
        path="/console/api/workspaces/current/plugin/list?page=1&page_size=50",
        headers=session.headers(),
    )
    installed_identifiers = {
        plugin.get("plugin_unique_identifier")
        for plugin in plugin_list_payload.get("plugins", [])
    }
    logger.info(
        "Dify plugin list status=%s plugin_count=%s sample_plugins=%s",
        list_status,
        plugin_list_payload.get("total"),
        sorted(identifier for identifier in installed_identifiers if identifier)[:6],
    )
    assert list_status == 200
    assert DIFY_OPENAI_PLUGIN_IDENTIFIER in installed_identifiers

    _configure_dify_openai_provider_for_litellm(blackbox_stack, session)


def test_dify_chat_app_can_execute_against_the_live_litellm_backend(blackbox_stack) -> None:
    session = _dify_login(blackbox_stack)
    _configure_dify_openai_provider_for_litellm(blackbox_stack, session)
    created_app: dict | None = None

    try:
        created_app = _create_dify_chat_app(
            blackbox_stack,
            session,
            name_prefix="blackbox-chat-exec",
        )
        app_id = created_app["id"]

        api_key_status, _, api_key_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/apps/{app_id}/api-keys",
            headers=session.headers(),
        )
        logger.info(
            "Dify create app api key status=%s app_id=%s api_key_prefix=%s",
            api_key_status,
            app_id,
            api_key_payload["token"][:12],
        )
        assert api_key_status == 201

        chat_status, _, chat_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path="/v1/chat-messages",
            headers={"Authorization": f"Bearer {api_key_payload['token']}"},
            json_body={
                "inputs": {},
                "query": "Reply with exactly blackbox-ok",
                "response_mode": "blocking",
                "conversation_id": "",
                "user": f"blackbox-{uuid4().hex[:8]}",
            },
            timeout_seconds=180.0,
        )
        logger.info(
            "Dify live chat status=%s app_id=%s task_id=%s answer=%s usage=%s",
            chat_status,
            app_id,
            chat_payload.get("task_id"),
            chat_payload.get("answer"),
            chat_payload.get("metadata", {}).get("usage"),
        )
        assert chat_status == 200
        assert chat_payload["mode"] == "chat"
        assert chat_payload["answer"].strip() == "blackbox-ok"
        assert chat_payload["conversation_id"]
    finally:
        if created_app is not None:
            _delete_dify_app(blackbox_stack, session, app_id=created_app["id"])


def test_dify_agent_chat_code_tool_executes_through_the_live_sandbox_and_records_agent_thoughts(
    blackbox_stack,
) -> None:
    session = _dify_login(blackbox_stack)
    _configure_dify_openai_provider_for_litellm(blackbox_stack, session)
    created_app: dict | None = None
    expected_result = str(sum(index * index for index in range(1, 151)))

    try:
        created_app = _create_dify_agent_chat_app(
            blackbox_stack,
            session,
            name_prefix="blackbox-agent-code",
        )
        app_id = created_app["id"]

        tool_list_status, _, tool_list_payload = _dify_container_http_json(
            blackbox_stack,
            method="GET",
            path="/console/api/workspaces/current/tool-provider/builtin/code/tools",
            headers=session.headers(),
        )
        logger.info(
            "Dify builtin code tool catalog status=%s payload=%s",
            tool_list_status,
            tool_list_payload,
        )
        assert tool_list_status == 200
        assert "simple_code" in json.dumps(tool_list_payload, ensure_ascii=False)

        update_model_config_status, _, update_model_config_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/apps/{app_id}/model-config",
            headers=session.headers(),
            json_body={
                "model": {
                    "provider": created_app["model_config"]["model"]["provider"],
                    "name": "gpt-4o-mini",
                    "mode": "chat",
                    "completion_params": {"temperature": 0},
                },
                "agent_mode": {
                    "enabled": True,
                    "strategy": "function_call",
                    "max_iteration": 3,
                    "prompt": None,
                    "tools": [
                        {
                            "enabled": True,
                            "provider_id": "code",
                            "provider_type": "builtin",
                            "tool_name": "simple_code",
                            "tool_parameters": {},
                        }
                    ],
                },
            },
            timeout_seconds=180.0,
        )
        logger.info(
            "Dify agent model-config update status=%s payload=%s",
            update_model_config_status,
            update_model_config_payload,
        )
        assert update_model_config_status == 200
        assert update_model_config_payload["result"] == "success"

        api_key_status, _, api_key_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/apps/{app_id}/api-keys",
            headers=session.headers(),
        )
        logger.info(
            "Dify create agent app api key status=%s app_id=%s api_key_prefix=%s",
            api_key_status,
            app_id,
            api_key_payload["token"][:12],
        )
        assert api_key_status == 201

        chat_status, _, chat_body = _dify_container_http(
            blackbox_stack,
            method="POST",
            path="/v1/chat-messages",
            headers={"Authorization": f"Bearer {api_key_payload['token']}"},
            json_body={
                "inputs": {},
                "query": (
                    "Use the code interpreter tool. Execute Python that prints "
                    "sum(i*i for i in range(1, 151)). Return only the numeric result."
                ),
                "response_mode": "streaming",
                "conversation_id": "",
                "user": f"blackbox-agent-{uuid4().hex[:8]}",
            },
            timeout_seconds=240.0,
        )
        sse_events = _parse_dify_sse_events(chat_body)
        conversation_id = next(
            (
                event.get("conversation_id")
                for event in sse_events
                if isinstance(event, dict) and event.get("conversation_id")
            ),
            "",
        )
        answer_fragments = [
            event.get("answer", "")
            for event in sse_events
            if isinstance(event, dict) and isinstance(event.get("answer"), str)
        ]
        streamed_answer = "".join(answer_fragments).strip()
        logger.info(
            "Dify agent streaming chat status=%s app_id=%s conversation_id=%s answer=%s event_count=%s events=%s",
            chat_status,
            app_id,
            conversation_id,
            streamed_answer,
            len(sse_events),
            sse_events,
        )
        assert chat_status == 200
        assert sse_events, f"Dify streaming response contained no SSE events: {chat_body}"
        assert conversation_id
        assert expected_result in streamed_answer

        deadline = time.time() + 120.0
        latest_messages_payload: dict = {}
        while time.time() < deadline:
            messages_status, _, latest_messages_payload = _dify_container_http_json(
                blackbox_stack,
                method="GET",
                path=(
                    f"/console/api/apps/{app_id}/chat-messages"
                    f"?conversation_id={conversation_id}&limit=20"
                ),
                headers=session.headers(),
            )
            logger.info(
                "Polled Dify console chat history status=%s message_count=%s payload=%s",
                messages_status,
                len(latest_messages_payload.get("data", [])),
                latest_messages_payload,
            )
            assert messages_status == 200
            messages = latest_messages_payload.get("data", [])
            if messages and messages[0].get("agent_thoughts"):
                break
            time.sleep(2)
        else:
            raise AssertionError(
                "Dify agent thoughts never materialized for the live sandbox execution: "
                f"{latest_messages_payload}"
            )

        latest_message = latest_messages_payload["data"][0]
        agent_thoughts = latest_message["agent_thoughts"]
        serialized_thoughts = json.dumps(agent_thoughts, ensure_ascii=False)
        logger.info(
            "Dify agent thoughts app_id=%s conversation_id=%s serialized=%s",
            app_id,
            conversation_id,
            serialized_thoughts,
        )

        assert agent_thoughts
        assert "simple_code" in serialized_thoughts
        assert expected_result in serialized_thoughts
    finally:
        if created_app is not None:
            _delete_dify_app(blackbox_stack, session, app_id=created_app["id"])


def test_dify_agent_chat_external_maths_plugin_executes_through_live_plugin_daemon_and_records_tool_result(
    blackbox_stack,
) -> None:
    session = _dify_login(blackbox_stack)
    _configure_dify_openai_provider_for_litellm(blackbox_stack, session)
    created_app: dict | None = None
    expected_answer = "140"

    installed_plugin, tool_provider = _ensure_dify_maths_tool_plugin_ready(
        blackbox_stack,
        session,
    )
    assert installed_plugin["plugin_id"] == DIFY_MATHS_PLUGIN_ID
    assert tool_provider["id"] == DIFY_MATHS_TOOL_PROVIDER_ID

    tool_list_status, _, tool_list_payload = _dify_container_http_json(
        blackbox_stack,
        method="GET",
        path=(
            "/console/api/workspaces/current/tool-provider/builtin/"
            f"{DIFY_MATHS_TOOL_PROVIDER_ID}/tools"
        ),
        headers=session.headers(),
    )
    logger.info(
        "Dify maths tool catalog status=%s provider_id=%s payload=%s",
        tool_list_status,
        DIFY_MATHS_TOOL_PROVIDER_ID,
        tool_list_payload,
    )
    assert tool_list_status == 200
    assert DIFY_MATHS_TOOL_NAME in json.dumps(tool_list_payload, ensure_ascii=False)

    credentials_status, _, credentials_payload = _dify_container_http_json(
        blackbox_stack,
        method="GET",
        path=(
            "/console/api/workspaces/current/tool-provider/builtin/"
            f"{DIFY_MATHS_TOOL_PROVIDER_ID}/credentials"
        ),
        headers=session.headers(),
    )
    logger.info(
        "Dify maths tool credentials status=%s provider_id=%s payload=%s",
        credentials_status,
        DIFY_MATHS_TOOL_PROVIDER_ID,
        credentials_payload,
    )
    assert credentials_status == 200
    assert credentials_payload == []

    try:
        created_app = _create_dify_agent_chat_app(
            blackbox_stack,
            session,
            name_prefix="blackbox-agent-maths",
        )
        app_id = created_app["id"]

        update_model_config_status, _, update_model_config_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/apps/{app_id}/model-config",
            headers=session.headers(),
            json_body={
                "model": {
                    "provider": created_app["model_config"]["model"]["provider"],
                    "name": "gpt-4o-mini",
                    "mode": "chat",
                    "completion_params": {"temperature": 0},
                },
                "agent_mode": {
                    "enabled": True,
                    "strategy": "function_call",
                    "max_iteration": 4,
                    "prompt": None,
                    "tools": [
                        {
                            "enabled": True,
                            "provider_id": DIFY_MATHS_TOOL_PROVIDER_ID,
                            "provider_type": "builtin",
                            "tool_name": DIFY_MATHS_TOOL_NAME,
                            "tool_parameters": {},
                        }
                    ],
                },
            },
            timeout_seconds=180.0,
        )
        logger.info(
            "Dify maths agent model-config update status=%s payload=%s",
            update_model_config_status,
            update_model_config_payload,
        )
        assert update_model_config_status == 200
        assert update_model_config_payload["result"] == "success"

        api_key_status, _, api_key_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/apps/{app_id}/api-keys",
            headers=session.headers(),
        )
        logger.info(
            "Dify create maths agent app api key status=%s app_id=%s api_key_prefix=%s",
            api_key_status,
            app_id,
            api_key_payload["token"][:12],
        )
        assert api_key_status == 201

        log_since = datetime.now(timezone.utc).isoformat()
        chat_status, _, chat_body = _dify_container_http(
            blackbox_stack,
            method="POST",
            path="/v1/chat-messages",
            headers={"Authorization": f"Bearer {api_key_payload['token']}"},
            json_body={
                "inputs": {},
                "query": "Use the maths tool to calculate (12+8)*7. Return only the numeric result.",
                "response_mode": "streaming",
                "conversation_id": "",
                "user": f"blackbox-agent-{uuid4().hex[:8]}",
            },
            timeout_seconds=240.0,
        )
        sse_events = _parse_dify_sse_events(chat_body)
        conversation_id = next(
            (
                event.get("conversation_id")
                for event in sse_events
                if isinstance(event, dict) and event.get("conversation_id")
            ),
            "",
        )
        answer_fragments = [
            event.get("answer", "")
            for event in sse_events
            if isinstance(event, dict) and isinstance(event.get("answer"), str)
        ]
        streamed_answer = "".join(answer_fragments).strip()
        logger.info(
            "Dify maths agent streaming chat status=%s app_id=%s conversation_id=%s answer=%s event_count=%s events=%s",
            chat_status,
            app_id,
            conversation_id,
            streamed_answer,
            len(sse_events),
            sse_events,
        )
        assert chat_status == 200
        assert sse_events, f"Dify streaming response contained no SSE events: {chat_body}"
        assert conversation_id
        assert expected_answer in streamed_answer

        deadline = time.time() + 120.0
        latest_messages_payload: dict = {}
        while time.time() < deadline:
            messages_status, _, latest_messages_payload = _dify_container_http_json(
                blackbox_stack,
                method="GET",
                path=(
                    f"/console/api/apps/{app_id}/chat-messages"
                    f"?conversation_id={conversation_id}&limit=20"
                ),
                headers=session.headers(),
            )
            logger.info(
                "Polled Dify maths chat history status=%s message_count=%s payload=%s",
                messages_status,
                len(latest_messages_payload.get("data", [])),
                latest_messages_payload,
            )
            assert messages_status == 200
            messages = latest_messages_payload.get("data", [])
            if messages and messages[0].get("agent_thoughts"):
                break
            time.sleep(2)
        else:
            raise AssertionError(
                "Dify maths agent thoughts never materialized for the live plugin execution: "
                f"{latest_messages_payload}"
            )

        latest_message = latest_messages_payload["data"][0]
        serialized_message = json.dumps(latest_message, ensure_ascii=False)
        serialized_thoughts = json.dumps(latest_message["agent_thoughts"], ensure_ascii=False)
        logger.info(
            "Dify maths message app_id=%s conversation_id=%s message=%s thoughts=%s",
            app_id,
            conversation_id,
            serialized_message,
            serialized_thoughts,
        )

        assert latest_message.get("answer", "").strip() == expected_answer
        assert latest_message["agent_thoughts"]
        assert DIFY_MATHS_TOOL_NAME in serialized_message
        assert "(12+8)*7" in serialized_message
        assert expected_answer in serialized_message

        plugin_daemon_logs = _wait_for_dify_plugin_daemon_log_markers(
            since=log_since,
            required_markers=[
                "provider=maths&plugin_id=langgenius%2Fmaths",
                "/dispatch/tool/invoke",
            ],
            timeout_seconds=90.0,
        )
        logger.info(
            "Confirmed live Dify plugin-daemon invocation app_id=%s conversation_id=%s log_tail=%s",
            app_id,
            conversation_id,
            plugin_daemon_logs[-2000:],
        )
    finally:
        if created_app is not None:
            _delete_dify_app(blackbox_stack, session, app_id=created_app["id"])


def test_dify_dataset_text_import_indexes_and_hit_testing_recalls_live_knowledge(blackbox_stack) -> None:
    session = _dify_login(blackbox_stack)
    _configure_dify_openai_provider_for_litellm(blackbox_stack, session)
    created_dataset: dict | None = None
    created_dataset_api_key: dict | None = None
    created_dataset_api_key_is_new = False

    try:
        created_dataset = _create_dify_dataset(
            blackbox_stack,
            session,
            name_prefix="blackbox-knowledge",
            indexing_technique="high_quality",
        )
        dataset_id = created_dataset["id"]
        _patch_dify_dataset_for_full_text_hit_testing(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
        )
        dataset_api_key, created_dataset_api_key_is_new = _create_dify_dataset_api_key(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
        )
        if created_dataset_api_key_is_new:
            created_dataset_api_key = dataset_api_key
        document_name = f"knowledge-{uuid4().hex[:8]}.md"
        retrieval_query = "Task Center PostgreSQL Outline Graphiti"
        document_text = (
            "Task Center stores task state in PostgreSQL and updates Outline documents. "
            "Graphiti stores graph projections for downstream search. "
            "Keywords: Task Center PostgreSQL Outline Graphiti."
        )

        create_document_status, _, create_document_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/v1/datasets/{dataset_id}/document/create-by-text",
            headers={"Authorization": f"Bearer {dataset_api_key['token']}"},
            json_body={
                "name": document_name,
                "text": document_text,
                "indexing_technique": "high_quality",
            },
            timeout_seconds=180.0,
        )
        logger.info(
            "Dify create-by-text status=%s payload=%s",
            create_document_status,
            create_document_payload,
        )
        assert create_document_status == 200
        document_id = create_document_payload["document"]["id"]
        assert create_document_payload["document"]["indexing_status"] in {"waiting", "indexing", "parsing"}

        indexed_document = _wait_for_dify_document_indexing_completion(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
            document_id=document_id,
        )
        assert indexed_document["name"] == document_name
        assert indexed_document["indexing_status"] == "completed"

        hit_status, _, hit_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/datasets/{dataset_id}/hit-testing",
            headers=session.headers(),
            json_body={
                "query": retrieval_query,
                "retrieval_model": {
                    "search_method": "full_text_search",
                    "reranking_enable": False,
                    "top_k": 3,
                    "score_threshold_enabled": False,
                },
            },
            timeout_seconds=180.0,
        )
        logger.info(
            "Dify hit-testing status=%s payload=%s",
            hit_status,
            hit_payload,
        )
        assert hit_status == 200
        assert hit_payload["query"]["content"] == retrieval_query
        assert hit_payload["records"]

        serialized_payload = json.dumps(hit_payload, ensure_ascii=False)
        assert document_id in serialized_payload
        assert "postgresql" in serialized_payload.lower()
        assert "task center" in serialized_payload.lower()
    finally:
        if created_dataset_api_key_is_new and created_dataset_api_key is not None:
            _delete_dify_dataset_api_key_via_db(blackbox_stack, api_key_id=created_dataset_api_key["id"])
        if created_dataset is not None:
            _delete_dify_dataset(blackbox_stack, session, dataset_id=created_dataset["id"])


def test_dify_dataset_multiple_text_documents_can_be_listed_updated_deleted_and_searched_live(
    blackbox_stack,
) -> None:
    session = _dify_login(blackbox_stack)
    _configure_dify_openai_provider_for_litellm(blackbox_stack, session)
    created_dataset: dict | None = None
    created_dataset_api_key: dict | None = None
    created_dataset_api_key_is_new = False

    try:
        created_dataset = _create_dify_dataset(
            blackbox_stack,
            session,
            name_prefix="blackbox-multi-doc",
            indexing_technique="high_quality",
        )
        dataset_id = created_dataset["id"]
        _patch_dify_dataset_for_full_text_hit_testing(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
        )
        dataset_api_key, created_dataset_api_key_is_new = _create_dify_dataset_api_key(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
        )
        if created_dataset_api_key_is_new:
            created_dataset_api_key = dataset_api_key

        first_document_name = f"taskcenter-{uuid4().hex[:8]}.md"
        second_document_name = f"graphiti-{uuid4().hex[:8]}.md"
        first_document_text = (
            "Task Center stores durable task state in PostgreSQL and uses Hatchet "
            "to dispatch Outline write executions."
        )
        second_document_text = (
            "Graphiti projects Atlas knowledge into searchable facts and keeps "
            "PostgreSQL-related architecture notes queryable."
        )

        create_first_status, _, create_first_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/v1/datasets/{dataset_id}/document/create-by-text",
            headers={"Authorization": f"Bearer {dataset_api_key['token']}"},
            json_body={
                "name": first_document_name,
                "text": first_document_text,
                "indexing_technique": "high_quality",
            },
            timeout_seconds=180.0,
        )
        create_second_status, _, create_second_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/v1/datasets/{dataset_id}/document/create-by-text",
            headers={"Authorization": f"Bearer {dataset_api_key['token']}"},
            json_body={
                "name": second_document_name,
                "text": second_document_text,
                "indexing_technique": "high_quality",
            },
            timeout_seconds=180.0,
        )
        logger.info(
            "Dify multi-doc create statuses first=%s second=%s payloads first=%s second=%s",
            create_first_status,
            create_second_status,
            create_first_payload,
            create_second_payload,
        )
        assert create_first_status == 200
        assert create_second_status == 200
        first_document_id = create_first_payload["document"]["id"]
        second_document_id = create_second_payload["document"]["id"]

        _wait_for_dify_document_indexing_completion(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
            document_id=first_document_id,
        )
        _wait_for_dify_document_indexing_completion(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
            document_id=second_document_id,
        )
        listed_documents_payload = _wait_for_dify_service_document_membership(
            blackbox_stack,
            dataset_id=dataset_id,
            dataset_api_key=dataset_api_key["token"],
            present_ids={first_document_id, second_document_id},
        )
        logger.info("Dify multi-doc service listing payload=%s", listed_documents_payload)

        graphiti_hit_status, _, graphiti_hit_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/datasets/{dataset_id}/hit-testing",
            headers=session.headers(),
            json_body={
                "query": "Graphiti PostgreSQL searchable facts",
                "retrieval_model": {
                    "search_method": "full_text_search",
                    "reranking_enable": False,
                    "top_k": 5,
                    "score_threshold_enabled": False,
                },
            },
            timeout_seconds=180.0,
        )
        logger.info(
            "Dify multi-doc Graphiti retrieval status=%s payload=%s",
            graphiti_hit_status,
            graphiti_hit_payload,
        )
        assert graphiti_hit_status == 200
        serialized_graphiti_payload = json.dumps(graphiti_hit_payload, ensure_ascii=False)
        assert second_document_id in serialized_graphiti_payload
        assert "graphiti" in serialized_graphiti_payload.lower()

        update_status, _, update_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/v1/datasets/{dataset_id}/documents/{first_document_id}/update-by-text",
            headers={"Authorization": f"Bearer {dataset_api_key['token']}"},
            json_body={
                "name": f"{first_document_name}-updated",
                "text": (
                    "ClawCluster decides the plan, then Hatchet runs the durable "
                    "dispatch steps that update Outline."
                ),
                "doc_form": "text_model",
                "doc_language": "English",
            },
            timeout_seconds=180.0,
        )
        logger.info("Dify update-by-text status=%s payload=%s", update_status, update_payload)
        assert update_status == 200
        updated_document_id = update_payload["document"]["id"]
        _wait_for_dify_document_indexing_completion(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
            document_id=updated_document_id,
        )

        clawcluster_hit_status, _, clawcluster_hit_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/datasets/{dataset_id}/hit-testing",
            headers=session.headers(),
            json_body={
                "query": "ClawCluster Hatchet durable dispatch Outline",
                "retrieval_model": {
                    "search_method": "full_text_search",
                    "reranking_enable": False,
                    "top_k": 5,
                    "score_threshold_enabled": False,
                },
            },
            timeout_seconds=180.0,
        )
        logger.info(
            "Dify update retrieval status=%s payload=%s",
            clawcluster_hit_status,
            clawcluster_hit_payload,
        )
        assert clawcluster_hit_status == 200
        serialized_update_payload = json.dumps(clawcluster_hit_payload, ensure_ascii=False)
        assert updated_document_id in serialized_update_payload
        assert "clawcluster" in serialized_update_payload.lower()
        assert "hatchet" in serialized_update_payload.lower()

        delete_status, _, delete_body = _dify_container_http(
            blackbox_stack,
            method="DELETE",
            path=f"/v1/datasets/{dataset_id}/documents/{second_document_id}",
            headers={"Authorization": f"Bearer {dataset_api_key['token']}"},
            timeout_seconds=120.0,
        )
        logger.info(
            "Dify document delete status=%s document_id=%s body=%s",
            delete_status,
            second_document_id,
            delete_body,
        )
        assert delete_status == 204
        _wait_for_dify_service_document_membership(
            blackbox_stack,
            dataset_id=dataset_id,
            dataset_api_key=dataset_api_key["token"],
            present_ids={updated_document_id},
            absent_ids={second_document_id},
            timeout_seconds=90.0,
        )
    finally:
        if created_dataset_api_key_is_new and created_dataset_api_key is not None:
            _delete_dify_dataset_api_key_via_db(blackbox_stack, api_key_id=created_dataset_api_key["id"])
        if created_dataset is not None:
            _delete_dify_dataset(blackbox_stack, session, dataset_id=created_dataset["id"])


def test_dify_dataset_file_import_indexes_and_is_retrievable_via_hit_testing_live(
    blackbox_stack,
) -> None:
    session = _dify_login(blackbox_stack)
    _configure_dify_openai_provider_for_litellm(blackbox_stack, session)
    created_dataset: dict | None = None
    created_dataset_api_key: dict | None = None
    created_dataset_api_key_is_new = False

    try:
        created_dataset = _create_dify_dataset(
            blackbox_stack,
            session,
            name_prefix="blackbox-file-import",
            indexing_technique="high_quality",
        )
        dataset_id = created_dataset["id"]
        _patch_dify_dataset_for_full_text_hit_testing(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
        )
        dataset_api_key, created_dataset_api_key_is_new = _create_dify_dataset_api_key(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
        )
        if created_dataset_api_key_is_new:
            created_dataset_api_key = dataset_api_key

        file_name = f"outline-history-{uuid4().hex[:8]}.txt"
        retrieval_marker = f"blackboxretrieval{uuid4().hex[:12]}"
        file_body = (
            "Outline keeps local revision history so the team can restore earlier "
            "document states, and MinIO stores exported snapshots for archival. "
            f"Retrieval marker {retrieval_marker} confirms the imported file can be searched."
        ).encode("utf-8")

        create_file_status, _, create_file_payload = _dify_container_http_multipart_json(
            blackbox_stack,
            method="POST",
            path=f"/v1/datasets/{dataset_id}/document/create-by-file",
            headers={"Authorization": f"Bearer {dataset_api_key['token']}"},
            form_fields={
                "data": json.dumps(
                    {
                        "indexing_technique": "high_quality",
                        "doc_form": "text_model",
                        "doc_language": "English",
                        "process_rule": {"mode": "automatic"},
                    }
                )
            },
            file_name=file_name,
            file_content=file_body,
            content_type="text/plain",
            timeout_seconds=240.0,
        )
        logger.info(
            "Dify create-by-file status=%s payload=%s",
            create_file_status,
            create_file_payload,
        )
        assert create_file_status == 200
        document_id = create_file_payload["document"]["id"]

        indexed_document = _wait_for_dify_document_indexing_completion(
            blackbox_stack,
            session,
            dataset_id=dataset_id,
            document_id=document_id,
            timeout_seconds=240.0,
        )
        assert indexed_document["name"] == file_name

        hit_status, _, hit_payload = _dify_container_http_json(
            blackbox_stack,
            method="POST",
            path=f"/console/api/datasets/{dataset_id}/hit-testing",
            headers=session.headers(),
            json_body={
                "query": retrieval_marker,
                "retrieval_model": {
                    "search_method": "full_text_search",
                    "reranking_enable": False,
                    "top_k": 5,
                    "score_threshold_enabled": False,
                },
            },
            timeout_seconds=180.0,
        )
        logger.info("Dify file-import hit-testing status=%s payload=%s", hit_status, hit_payload)
        assert hit_status == 200
        serialized_payload = json.dumps(hit_payload, ensure_ascii=False)
        assert document_id in serialized_payload
        assert retrieval_marker in serialized_payload.lower()
        assert "minio" in serialized_payload.lower()
    finally:
        if created_dataset_api_key_is_new and created_dataset_api_key is not None:
            _delete_dify_dataset_api_key_via_db(blackbox_stack, api_key_id=created_dataset_api_key["id"])
        if created_dataset is not None:
            _delete_dify_dataset(blackbox_stack, session, dataset_id=created_dataset["id"])
