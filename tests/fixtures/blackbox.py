from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import shlex
import socket
import string
import subprocess
import time
from contextlib import contextmanager
from urllib.parse import urlencode, urlsplit
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

import httpx
import pytest


ROOT_DIR = Path(__file__).resolve().parents[2]
COMPOSE_FILES = ["docker-compose.yml", "docker-compose.apps.yml"]
APP_STACK_SERVICES = [
    "supabase-kong",
    "litellm",
    "dify-api",
    "dify-web",
    "dify-worker",
    "dify-plugin-daemon",
    "dify-sandbox",
    "hatchet-engine",
    "hatchet-dashboard",
    "graphiti-server",
    "langfuse-web",
    "langfuse-worker",
    "n8n",
    "outline",
    "gitlab",
]
APP_REQUIRED_CONTAINERS = [
    "supabase-kong",
    "supabase-auth",
    "echothink-litellm",
    "echothink-dify-api-1",
    "echothink-dify-web",
    "echothink-dify-worker-1",
    "echothink-dify-plugin-daemon-1",
    "echothink-dify-sandbox-1",
    "echothink-hatchet-engine-1",
    "echothink-hatchet-dashboard-1",
    "echothink-graphiti-server-1",
    "langfuse-web",
    "langfuse-worker",
    "n8n",
    "outline",
    "gitlab",
]
INFRA_STACK_SERVICES = [
    "postgres",
    "redis",
    "minio",
]
INFRA_REQUIRED_CONTAINERS = [
    "echothink-postgres",
    "echothink-redis",
    "echothink-minio",
]
NGINX_UPSTREAM_STACK_SERVICES = [
    "postgres",
    "redis",
    "minio",
    "litellm",
    "outline",
]
NGINX_UPSTREAM_REQUIRED_CONTAINERS = [
    "echothink-postgres",
    "echothink-redis",
    "echothink-minio",
    "echothink-litellm",
    "outline",
]
NGINX_BLACKBOX_CONF_FILES = ("outline.conf", "litellm.conf", "minio.conf")
NGINX_BLACKBOX_CONTAINER = "echothink-nginx-blackbox"
NGINX_INTERNAL_NETWORK = "echothink_echothink-internal"
NGINX_PUBLIC_NETWORK = "echothink_echothink-public"
TASKCENTER_DIR = ROOT_DIR / "services" / "taskcenter"
TASKCENTER_MIGRATION_PATH = TASKCENTER_DIR / "migrations" / "001_initial_schema.sql"
TASKCENTER_TEST_IMAGE = "echothink-taskcenter-test:latest"
TASKCENTER_LIVE_DB_NAME_PREFIX = "taskcenter_live"
TASKCENTER_LIVE_DB_USER_PREFIX = "taskcenter_user"
TASKCENTER_LIVE_DB_PASSWORD = "taskcenter_test_password"
HATCHET_DASHBOARD_CONTAINER = "echothink-hatchet-dashboard-1"
HATCHET_DASHBOARD_INTERNAL_URL = "http://localhost:8080"
HATCHET_TENANT_ID = "707d0855-80ab-4e1f-a156-f1c4546cbf52"
HATCHET_ADMIN_USER_ID = "f2950c46-a061-44ea-a592-76132773dc4b"
HATCHET_ADMIN_EMAIL = "admin@example.com"
HATCHET_ADMIN_PASSWORD = "Admin123!!"
HATCHET_ADMIN_PASSWORD_HASH = "$2a$10$OcA9OXXDZJughzraGnwQUen2gU4fWeKof2Dk5yXlNT4eqdhBhHkgm"
OUTLINE_BASE_URL = "http://127.0.0.1:3200"
OUTLINE_CONTAINER_URL = "http://outline:3000"
LANGFUSE_BASE_URL = "http://127.0.0.1:3100"
CLAWCLUSTER_BRIDGE_ALIAS = "clawcluster-bridge"
logger = logging.getLogger("tests.blackbox")
_taskcenter_image_built = False


def _require_docker() -> None:
    try:
        logger.info("Checking Docker daemon availability for black-box stack")
        subprocess.run(
            ["docker", "info"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        logger.info("Docker daemon is available for black-box stack")
    except Exception as error:  # pragma: no cover - only hit on misconfigured hosts
        pytest.skip(f"Docker is required for black-box infra tests: {error}")


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key] = value
    return values


def _docker_compose_command() -> list[str]:
    command = ["docker", "compose", "--env-file", ".env"]
    for compose_file in COMPOSE_FILES:
        command.extend(["-f", compose_file])
    return command


def _container_state(container_name: str) -> tuple[str | None, str | None]:
    completed = subprocess.run(
        ["docker", "inspect", container_name],
        capture_output=True,
        check=False,
        cwd=ROOT_DIR,
        text=True,
    )
    if completed.returncode != 0:
        return None, None

    payload = json.loads(completed.stdout)[0]
    state = payload["State"]["Status"]
    health = payload["State"].get("Health", {}).get("Status")
    return state, health


def _wait_for_container(container_name: str, *, timeout_seconds: int = 900) -> None:
    deadline = time.time() + timeout_seconds
    logger.info("Waiting for container=%s to become ready", container_name)

    while time.time() < deadline:
        state, health = _container_state(container_name)
        if state == "running" and (health in (None, "healthy")):
            logger.info(
                "Container=%s is ready with state=%s health=%s",
                container_name,
                state,
                health or "n/a",
            )
            return
        time.sleep(5)

    raise TimeoutError(f"Timed out waiting for container {container_name} to become ready")


def _compose_env(env_values: dict[str, str]) -> dict[str, str]:
    compose_env = os.environ.copy()
    compose_env.setdefault(
        "TASKCENTER_DB_PASSWORD",
        env_values.get("TASKCENTER_DB_PASSWORD", "CHANGE_ME_TASKCENTER_DB_PASSWORD"),
    )
    compose_env.setdefault(
        "TASKCENTER_SECRET_KEY",
        env_values.get("TASKCENTER_SECRET_KEY", "test-secret"),
    )
    return compose_env


def _ensure_stack_running(
    env_values: dict[str, str],
    *,
    stack_services: list[str],
    required_containers: list[str],
    description: str,
) -> None:
    compose_command = _docker_compose_command() + ["up", "-d", *stack_services]

    logger.info("Ensuring %s stack is running with services=%s", description, stack_services)
    subprocess.run(
        compose_command,
        cwd=ROOT_DIR,
        env=_compose_env(env_values),
        check=True,
        text=True,
    )

    for container_name in required_containers:
        _wait_for_container(container_name)


def _render_nginx_blackbox_config(target_dir: Path, *, domain: str) -> None:
    source_dir = ROOT_DIR / "services" / "nginx"
    confd_dir = target_dir / "conf.d"
    confd_dir.mkdir(parents=True, exist_ok=True)

    nginx_conf = (source_dir / "nginx.conf").read_text(encoding="utf-8")
    (target_dir / "nginx.conf").write_text(nginx_conf, encoding="utf-8")

    for filename in NGINX_BLACKBOX_CONF_FILES:
        rendered = (source_dir / "conf.d" / filename).read_text(encoding="utf-8").replace(
            "${DOMAIN}",
            domain,
        )
        (confd_dir / filename).write_text(rendered, encoding="utf-8")


def _remove_container_if_exists(container_name: str) -> None:
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        cwd=ROOT_DIR,
        capture_output=True,
        check=False,
        text=True,
    )


def _find_free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_http_ready(
    stack: BlackboxStack,
    url: str,
    *,
    headers: dict[str, str],
    timeout_seconds: float = 30.0,
) -> None:
    deadline = time.time() + timeout_seconds
    last_error: Exception | None = None
    logger.info("Waiting for HTTP readiness probe url=%s headers=%s", url, headers)

    while time.time() < deadline:
        try:
            response = stack.request(
                "GET",
                url,
                headers=headers,
                follow_redirects=False,
                timeout_seconds=5.0,
            )
            logger.info("HTTP readiness probe url=%s returned status=%s", url, response.status_code)
            return
        except httpx.HTTPError as error:
            last_error = error
            logger.info("HTTP readiness probe url=%s still warming up error=%s", url, error)
            time.sleep(1)

    raise TimeoutError(f"Timed out waiting for HTTP readiness on {url}") from last_error


def _random_suffix(length: int = 8) -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _merge_response_cookies(
    cookie_jar: dict[str, str],
    response: httpx.Response,
) -> None:
    for set_cookie in response.headers.get_list("set-cookie"):
        cookie_pair = set_cookie.split(";", 1)[0].strip()
        if "=" not in cookie_pair:
            continue
        name, value = cookie_pair.split("=", 1)
        cookie_jar[name] = value


def _cookie_header(cookie_jar: dict[str, str]) -> str:
    return "; ".join(f"{name}={value}" for name, value in cookie_jar.items())


def _docker_logs(container_name: str) -> str:
    completed = subprocess.run(
        ["docker", "logs", container_name],
        capture_output=True,
        check=False,
        cwd=ROOT_DIR,
        text=True,
    )
    return (completed.stdout or "") + (completed.stderr or "")


def _ensure_taskcenter_image_built() -> str:
    global _taskcenter_image_built
    if _taskcenter_image_built:
        return TASKCENTER_TEST_IMAGE

    existing_image = subprocess.run(
        ["docker", "image", "inspect", TASKCENTER_TEST_IMAGE],
        capture_output=True,
        check=False,
        cwd=ROOT_DIR,
        text=True,
    )
    if existing_image.returncode == 0:
        logger.info(
            "Reusing existing Task Center image for live black-box tests tag=%s",
            TASKCENTER_TEST_IMAGE,
        )
        _taskcenter_image_built = True
        return TASKCENTER_TEST_IMAGE

    logger.info("Building Task Center image for live black-box tests tag=%s", TASKCENTER_TEST_IMAGE)
    subprocess.run(
        ["docker", "build", "--tag", TASKCENTER_TEST_IMAGE, "."],
        check=True,
        cwd=TASKCENTER_DIR,
        text=True,
    )
    _taskcenter_image_built = True
    return TASKCENTER_TEST_IMAGE


def _run_docker_container(
    *,
    name: str,
    image: str,
    network: str,
    network_aliases: list[str] | None = None,
    additional_networks: list[str] | None = None,
    env: dict[str, str] | None = None,
    command: list[str] | None = None,
    publish_port: tuple[int, int] | None = None,
    volumes: list[tuple[Path, str, str]] | None = None,
) -> None:
    _remove_container_if_exists(name)

    run_command = [
        "docker",
        "run",
        "--detach",
        "--name",
        name,
        "--network",
        network,
    ]
    for alias in network_aliases or []:
        run_command.extend(["--network-alias", alias])
    if publish_port is not None:
        host_port, container_port = publish_port
        run_command.extend(["--publish", f"127.0.0.1:{host_port}:{container_port}"])
    for key, value in sorted((env or {}).items()):
        run_command.extend(["--env", f"{key}={value}"])
    for source, target, mode in volumes or []:
        run_command.extend(["--volume", f"{source}:{target}:{mode}"])
    run_command.append(image)
    run_command.extend(command or [])

    logger.info(
        "Starting container=%s image=%s network=%s additional_networks=%s publish_port=%s command=%s",
        name,
        image,
        network,
        additional_networks or [],
        publish_port,
        command or ["<default>"],
    )
    subprocess.run(
        run_command,
        capture_output=True,
        check=True,
        cwd=ROOT_DIR,
        text=True,
    )

    for extra_network in additional_networks or []:
        logger.info("Connecting container=%s to extra Docker network=%s", name, extra_network)
        subprocess.run(
            ["docker", "network", "connect", extra_network, name],
            capture_output=True,
            check=True,
            cwd=ROOT_DIR,
            text=True,
        )


def _psql_admin(env_values: dict[str, str], *, db_name: str, sql: str) -> str:
    logger.info("Executing PostgreSQL admin SQL on db=%s", db_name)
    completed = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            "echothink-postgres",
            "env",
            f"PGPASSWORD={env_values['POSTGRES_PASSWORD']}",
            "psql",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            db_name,
        ],
        input=sql,
        capture_output=True,
        check=False,
        cwd=ROOT_DIR,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"psql failed for db={db_name}: stdout={completed.stdout} stderr={completed.stderr}"
        )
    return completed.stdout


@dataclass(slots=True)
class TaskcenterLiveDatabase:
    database_url: str
    db_name: str
    db_user: str


def _prepare_taskcenter_live_database(
    env_values: dict[str, str],
    *,
    suffix: str | None = None,
) -> TaskcenterLiveDatabase:
    unique_suffix = (suffix or _random_suffix(6)).lower()
    db_name = f"{TASKCENTER_LIVE_DB_NAME_PREFIX}_{unique_suffix}"
    db_user = f"{TASKCENTER_LIVE_DB_USER_PREFIX}_{unique_suffix}"
    _psql_admin(
        env_values,
        db_name="postgres",
        sql=f"""
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{db_user}') THEN
        CREATE ROLE {db_user} LOGIN PASSWORD '{TASKCENTER_LIVE_DB_PASSWORD}';
    ELSE
        ALTER ROLE {db_user} WITH LOGIN PASSWORD '{TASKCENTER_LIVE_DB_PASSWORD}';
    END IF;
END
$$;

SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE datname = '{db_name}' AND pid <> pg_backend_pid();

DROP DATABASE IF EXISTS {db_name};
CREATE DATABASE {db_name} OWNER {db_user};
""",
    )

    migration_sql = TASKCENTER_MIGRATION_PATH.read_text(encoding="utf-8")
    _psql_admin(
        env_values,
        db_name=db_name,
        sql=f"""
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pg_trgm;
{migration_sql}

ALTER SCHEMA taskcenter OWNER TO {db_user};
GRANT USAGE, CREATE ON SCHEMA taskcenter TO {db_user};
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA taskcenter TO {db_user};
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA taskcenter TO {db_user};

DO $$
DECLARE
    type_record RECORD;
BEGIN
    FOR type_record IN
        SELECT type_def.typname
        FROM pg_type AS type_def
        JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
        WHERE namespace_def.nspname = 'taskcenter'
          AND type_def.typtype = 'e'
    LOOP
        EXECUTE format(
            'GRANT USAGE ON TYPE taskcenter.%I TO {db_user}',
            type_record.typname
        );
    END LOOP;
END
$$;
""",
    )

    return TaskcenterLiveDatabase(
        database_url=f"postgresql+asyncpg://{db_user}:{TASKCENTER_LIVE_DB_PASSWORD}@postgres:5432/{db_name}",
        db_name=db_name,
        db_user=db_user,
    )


def _destroy_taskcenter_live_database(
    env_values: dict[str, str],
    *,
    database: TaskcenterLiveDatabase,
) -> None:
    _psql_admin(
        env_values,
        db_name="postgres",
        sql=f"""
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE datname = '{database.db_name}' AND pid <> pg_backend_pid();

DROP DATABASE IF EXISTS {database.db_name};
DROP ROLE IF EXISTS {database.db_user};
""",
    )


def _reset_hatchet_admin_password(env_values: dict[str, str]) -> None:
    _psql_admin(
        env_values,
        db_name="hatchet",
        sql=f"""
UPDATE "User"
SET "emailVerified" = true
WHERE id = '{HATCHET_ADMIN_USER_ID}';

UPDATE "UserPassword"
SET hash = '{HATCHET_ADMIN_PASSWORD_HASH}'
WHERE "userId" = '{HATCHET_ADMIN_USER_ID}';
""",
    )


def _hatchet_login_cookie() -> str:
    response = subprocess.run(
        [
            "docker",
            "exec",
            HATCHET_DASHBOARD_CONTAINER,
            "curl",
            "-i",
            "-sS",
            "-X",
            "POST",
            f"{HATCHET_DASHBOARD_INTERNAL_URL}/api/v1/users/login",
            "-H",
            "Content-Type: application/json",
            "--data",
            json.dumps({"email": HATCHET_ADMIN_EMAIL, "password": HATCHET_ADMIN_PASSWORD}),
        ],
        capture_output=True,
        check=True,
        cwd=ROOT_DIR,
        text=True,
    )
    match = re.search(r"^Set-Cookie: hatchet=([^;]+);", response.stdout, flags=re.MULTILINE)
    if match is None:
        raise RuntimeError(f"Failed to obtain Hatchet session cookie: {response.stdout}")
    return match.group(1)


def _hatchet_create_api_token(cookie: str, *, name: str) -> str:
    response = subprocess.run(
        [
            "docker",
            "exec",
            HATCHET_DASHBOARD_CONTAINER,
            "curl",
            "-sS",
            "-X",
            "POST",
            f"{HATCHET_DASHBOARD_INTERNAL_URL}/api/v1/tenants/{HATCHET_TENANT_ID}/api-tokens",
            "-H",
            "Content-Type: application/json",
            "-H",
            f"Cookie: hatchet={cookie}",
            "--data",
            json.dumps({"name": name}),
        ],
        capture_output=True,
        check=True,
        cwd=ROOT_DIR,
        text=True,
    )
    payload = json.loads(response.stdout)
    token = payload.get("token")
    if not token:
        raise RuntimeError(f"Failed to create Hatchet API token: {response.stdout}")
    return str(token)


def _hatchet_api_json(
    token: str,
    method: str,
    path: str,
    *,
    json_body: Any | None = None,
) -> Any:
    command = [
        "docker",
        "exec",
        HATCHET_DASHBOARD_CONTAINER,
        "curl",
        "-sS",
        "-f",
        "-X",
        method.upper(),
        f"{HATCHET_DASHBOARD_INTERNAL_URL}{path}",
        "-H",
        f"Authorization: Bearer {token}",
    ]
    if json_body is not None:
        command.extend(
            [
                "-H",
                "Content-Type: application/json",
                "--data",
                json.dumps(json_body),
            ]
        )
    completed = subprocess.run(
        command,
        capture_output=True,
        check=True,
        cwd=ROOT_DIR,
        text=True,
    )
    return json.loads(completed.stdout)


def _wait_for_hatchet_workflow_registration(
    *,
    token: str,
    workflow_name: str,
    timeout_seconds: float = 60.0,
) -> None:
    deadline = time.time() + timeout_seconds
    logger.info("Waiting for Hatchet workflow registration workflow_name=%s", workflow_name)
    while time.time() < deadline:
        payload = _hatchet_api_json(
            token,
            "GET",
            f"/api/v1/tenants/{HATCHET_TENANT_ID}/workflows?name={workflow_name}",
        )
        rows = payload.get("rows", []) if isinstance(payload, dict) else []
        if rows:
            logger.info("Hatchet workflow=%s is now registered", workflow_name)
            return
        time.sleep(1)

    raise TimeoutError(f"Timed out waiting for Hatchet workflow {workflow_name} to register")


def _wait_for_hatchet_run_status(
    *,
    token: str,
    run_id: str,
    expected_statuses: set[str],
    timeout_seconds: float = 60.0,
) -> str:
    deadline = time.time() + timeout_seconds
    normalized_expected = {status.upper() for status in expected_statuses}
    latest_status = "UNKNOWN"
    logger.info(
        "Waiting for Hatchet run_id=%s to reach statuses=%s",
        run_id,
        sorted(normalized_expected),
    )

    while time.time() < deadline:
        latest_status = str(
            _hatchet_api_json(
                token,
                "GET",
                f"/api/v1/stable/workflow-runs/{run_id}/status",
            )
        ).upper()
        if latest_status in normalized_expected:
            logger.info("Hatchet run_id=%s reached status=%s", run_id, latest_status)
            return latest_status
        time.sleep(1)

    raise TimeoutError(
        f"Timed out waiting for Hatchet run {run_id} to reach {sorted(normalized_expected)}; "
        f"last_status={latest_status}"
    )


def _hatchet_sdk_cancel_run(run_id: str, *, token: str) -> None:
    image = _ensure_taskcenter_image_built()
    logger.info("Cancelling Hatchet run_id=%s through SDK helper", run_id)
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            NGINX_INTERNAL_NETWORK,
            "--env",
            f"HATCHET_CLIENT_TOKEN={token}",
            "--env",
            "HATCHET_CLIENT_SERVER_URL=http://hatchet-dashboard:8080",
            "--env",
            "HATCHET_CLIENT_HOST_PORT=hatchet-engine:7070",
            "--env",
            "HATCHET_CLIENT_TLS_STRATEGY=none",
            image,
            "python",
            "-c",
            f"from hatchet_sdk import Hatchet; Hatchet().runs.cancel('{run_id}')",
        ],
        capture_output=True,
        check=True,
        cwd=ROOT_DIR,
        text=True,
    )


def _wait_for_container_exit(container_name: str, *, timeout_seconds: float = 60.0) -> None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        state, _ = _container_state(container_name)
        if state == "exited":
            return
        time.sleep(1)
    raise TimeoutError(f"Timed out waiting for container {container_name} to exit")


def _outline_headers_for_auth(env_values: dict[str, str], token: str) -> dict[str, str]:
    parsed = urlsplit(env_values.get("OUTLINE_URL", "https://localhost"))
    return {
        "Authorization": f"Bearer {token}",
        "Host": parsed.netloc,
        "X-Forwarded-Proto": parsed.scheme or "https",
        "X-Forwarded-Ssl": "on" if (parsed.scheme or "https") == "https" else "off",
    }


def _seed_outline_api_access(env_values: dict[str, str]) -> tuple[str, str, str, str]:
    suffix = _random_suffix(10)
    now = datetime.now(timezone.utc).isoformat()
    team_id = str(uuid4())
    user_id = str(uuid4())
    collection_id = str(uuid4())
    api_key_id = str(uuid4())
    token = f"ol_api_{secrets.token_hex(19)}"
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    collection_url_id = suffix[:10]
    subdomain = f"bbx{suffix[:8]}"
    email = f"outline-{suffix}@example.com"

    _psql_admin(
        env_values,
        db_name="outline",
        sql=f"""
INSERT INTO teams (id, name, "createdAt", "updatedAt", subdomain)
VALUES ('{team_id}', 'Blackbox Team {suffix}', '{now}', '{now}', '{subdomain}');

INSERT INTO users (id, email, name, role, "teamId", "createdAt", "updatedAt", "notificationSettings")
VALUES ('{user_id}', '{email}', 'Blackbox User {suffix}', 'admin', '{team_id}', '{now}', '{now}', '{{}}'::jsonb);

INSERT INTO collections (
    id,
    "urlId",
    name,
    "createdAt",
    "updatedAt",
    "teamId",
    "createdById",
    permission,
    "documentStructure"
)
VALUES (
    '{collection_id}',
    '{collection_url_id}',
    'Blackbox Collection {suffix}',
    '{now}',
    '{now}',
    '{team_id}',
    '{user_id}',
    'read_write',
    '[]'::jsonb
);

UPDATE teams
SET "defaultCollectionId" = '{collection_id}'
WHERE id = '{team_id}';

INSERT INTO "apiKeys" (
    id,
    name,
    "userId",
    "createdAt",
    "updatedAt",
    hash,
    last4,
    scope
)
VALUES (
    '{api_key_id}',
    'Blackbox API Key {suffix}',
    '{user_id}',
    '{now}',
    '{now}',
    '{token_hash}',
    '{token[-4:]}',
    NULL
);
""",
    )

    return token, team_id, user_id, collection_id


def _bootstrap_langfuse_live_context(blackbox_stack: BlackboxStack) -> LangfuseLiveContext:
    suffix = _random_suffix(10)
    email = f"langfuse-{suffix}@example.com"
    password = "Admin123!!Admin123!!"
    organization_name = f"langfuse-org-{suffix}"
    project_name = f"langfuse-project-{suffix}"
    cookies: dict[str, str] = {}

    logger.info("Bootstrapping Langfuse live session email=%s", email)
    csrf_response = blackbox_stack.request("GET", f"{LANGFUSE_BASE_URL}/api/auth/csrf")
    csrf_response.raise_for_status()
    _merge_response_cookies(cookies, csrf_response)
    csrf_token = csrf_response.json()["csrfToken"]

    signup_response = blackbox_stack.request(
        "POST",
        f"{LANGFUSE_BASE_URL}/api/auth/signup",
        headers={
            "Content-Type": "application/json",
            "Origin": LANGFUSE_BASE_URL,
            "Referer": f"{LANGFUSE_BASE_URL}/auth/sign-up?targetPath=%2Fsetup",
            "Cookie": _cookie_header(cookies),
        },
        json_body={
            "name": f"Langfuse {suffix}",
            "email": email,
            "password": password,
        },
    )
    signup_response.raise_for_status()
    _merge_response_cookies(cookies, signup_response)

    login_response = blackbox_stack.request(
        "POST",
        f"{LANGFUSE_BASE_URL}/api/auth/callback/credentials",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": LANGFUSE_BASE_URL,
            "Referer": f"{LANGFUSE_BASE_URL}/auth/sign-up?targetPath=%2Fsetup",
            "Cookie": _cookie_header(cookies),
        },
        data=urlencode(
            {
                "email": email,
                "password": password,
                "callbackUrl": "/setup",
                "csrfToken": csrf_token,
                "json": "true",
            }
        ),
    )
    login_response.raise_for_status()
    _merge_response_cookies(cookies, login_response)

    session_response = blackbox_stack.request(
        "GET",
        f"{LANGFUSE_BASE_URL}/api/auth/session",
        headers={"Cookie": _cookie_header(cookies)},
    )
    session_response.raise_for_status()
    _merge_response_cookies(cookies, session_response)
    session_payload = session_response.json()
    user_id = session_payload["user"]["id"]
    logger.info("Langfuse live session authenticated user_id=%s", user_id)

    base_context = LangfuseLiveContext(
        stack=blackbox_stack,
        base_url=LANGFUSE_BASE_URL,
        cookies=cookies,
        email=email,
        password=password,
        user_id=user_id,
        organization_id="",
        organization_name=organization_name,
        project_id="",
        project_name=project_name,
        public_key="",
        secret_key="",
    )

    organization_payload = base_context.trpc_json(
        "organizations.create",
        {"name": organization_name},
        referer="/setup",
    )
    organization_id = organization_payload["id"]
    logger.info(
        "Created Langfuse organization organization_id=%s organization_name=%s",
        organization_id,
        organization_name,
    )

    project_payload = base_context.trpc_json(
        "projects.create",
        {"name": project_name, "orgId": organization_id},
        referer=f"/organization/{organization_id}/setup?orgstep=create-project",
    )
    project_id = project_payload["id"]
    logger.info(
        "Created Langfuse project project_id=%s project_name=%s",
        project_id,
        project_name,
    )

    api_key_payload = base_context.trpc_json(
        "projectApiKeys.create",
        {"projectId": project_id},
        referer=f"/project/{project_id}/traces",
    )
    logger.info(
        "Created Langfuse project key project_id=%s public_key=%s display_secret_key=%s",
        project_id,
        api_key_payload["publicKey"],
        api_key_payload["displaySecretKey"],
    )

    return LangfuseLiveContext(
        stack=blackbox_stack,
        base_url=LANGFUSE_BASE_URL,
        cookies=cookies,
        email=email,
        password=password,
        user_id=user_id,
        organization_id=organization_id,
        organization_name=organization_name,
        project_id=project_id,
        project_name=project_name,
        public_key=api_key_payload["publicKey"],
        secret_key=api_key_payload["secretKey"],
    )


@dataclass(slots=True)
class DockerWgetResult:
    status_code: int | None
    stdout: str
    stderr: str
    returncode: int


@dataclass(slots=True)
class NginxBlackboxRuntime:
    stack: BlackboxStack
    container_name: str
    base_url: str


@dataclass(slots=True)
class OutlineAuthenticatedContext:
    stack: BlackboxStack
    base_url: str
    headers: dict[str, str]
    team_id: str
    user_id: str
    collection_id: str
    token: str

    def api_request(
        self,
        endpoint: str,
        payload: dict[str, Any],
        *,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        merged_headers = dict(self.headers)
        merged_headers.update(headers or {})
        return self.stack.request(
            "POST",
            f"{self.base_url}/api/{endpoint}",
            headers=merged_headers,
            json_body=payload,
        )


@dataclass(slots=True)
class HatchetLiveAuth:
    stack: BlackboxStack
    token: str
    tenant_id: str

    def api_json(self, method: str, path: str, *, json_body: Any | None = None) -> Any:
        return _hatchet_api_json(self.token, method, path, json_body=json_body)


@dataclass(slots=True)
class HatchetLiveWorkerRuntime:
    stack: BlackboxStack
    auth: HatchetLiveAuth
    container_name: str
    workflow_name: str
    worker_name: str

    def api_json(self, method: str, path: str, *, json_body: Any | None = None) -> Any:
        return self.auth.api_json(method, path, json_body=json_body)


@dataclass(slots=True)
class HatchetStatusWorkerRuntime:
    stack: BlackboxStack
    auth: HatchetLiveAuth
    container_name: str
    worker_name: str
    running_workflow_name: str
    failing_workflow_name: str

    def trigger_running(self, *, marker: str) -> str:
        payload = self.auth.api_json(
            "POST",
            f"/api/v1/stable/tenants/{self.auth.tenant_id}/workflow-runs/trigger",
            json_body={
                "workflowName": self.running_workflow_name,
                "input": {"marker": marker},
            },
        )
        return str(payload["run"]["metadata"]["id"])

    def trigger_failing(self, *, marker: str) -> str:
        payload = self.auth.api_json(
            "POST",
            f"/api/v1/stable/tenants/{self.auth.tenant_id}/workflow-runs/trigger",
            json_body={
                "workflowName": self.failing_workflow_name,
                "input": {"marker": marker},
            },
        )
        return str(payload["run"]["metadata"]["id"])

    def wait_for_status(self, run_id: str, *statuses: str, timeout_seconds: float = 60.0) -> str:
        return _wait_for_hatchet_run_status(
            token=self.auth.token,
            run_id=run_id,
            expected_statuses=set(statuses),
            timeout_seconds=timeout_seconds,
        )

    def cancel(self, run_id: str) -> None:
        _hatchet_sdk_cancel_run(run_id, token=self.auth.token)


@dataclass(slots=True)
class HatchetAdvancedWorkerRuntime:
    stack: BlackboxStack
    auth: HatchetLiveAuth
    container_name: str
    worker_name: str
    multi_step_workflow_name: str
    retry_workflow_name: str
    timeout_workflow_name: str
    cancel_workflow_name: str

    def _trigger(self, workflow_name: str, *, marker: str, value: str | None = None) -> str:
        payload = self.auth.api_json(
            "POST",
            f"/api/v1/stable/tenants/{self.auth.tenant_id}/workflow-runs/trigger",
            json_body={
                "workflowName": workflow_name,
                "input": {
                    "marker": marker,
                    "value": value,
                },
            },
        )
        return str(payload["run"]["metadata"]["id"])

    def trigger_multi_step(self, *, marker: str, value: str | None = None) -> str:
        return self._trigger(self.multi_step_workflow_name, marker=marker, value=value)

    def trigger_retry(self, *, marker: str, value: str | None = None) -> str:
        return self._trigger(self.retry_workflow_name, marker=marker, value=value)

    def trigger_timeout(self, *, marker: str, value: str | None = None) -> str:
        return self._trigger(self.timeout_workflow_name, marker=marker, value=value)

    def trigger_cancel(self, *, marker: str, value: str | None = None) -> str:
        return self._trigger(self.cancel_workflow_name, marker=marker, value=value)

    def wait_for_status(self, run_id: str, *statuses: str, timeout_seconds: float = 60.0) -> str:
        return _wait_for_hatchet_run_status(
            token=self.auth.token,
            run_id=run_id,
            expected_statuses=set(statuses),
            timeout_seconds=timeout_seconds,
        )

    def details(self, run_id: str) -> dict[str, Any]:
        return self.auth.api_json(
            "GET",
            f"/api/v1/stable/workflow-runs/{run_id}",
        )

    def cancel(self, run_id: str) -> None:
        _hatchet_sdk_cancel_run(run_id, token=self.auth.token)


@dataclass(slots=True)
class LangfuseLiveContext:
    stack: BlackboxStack
    base_url: str
    cookies: dict[str, str]
    email: str
    password: str
    user_id: str
    organization_id: str
    organization_name: str
    project_id: str
    project_name: str
    public_key: str
    secret_key: str

    def _headers(self, headers: dict[str, str] | None = None) -> dict[str, str]:
        merged_headers = dict(headers or {})
        if self.cookies:
            merged_headers["Cookie"] = _cookie_header(self.cookies)
        return merged_headers

    def request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any | None = None,
        data: Any | None = None,
        timeout_seconds: float = 30.0,
    ) -> httpx.Response:
        response = self.stack.request(
            method,
            f"{self.base_url}{path}",
            headers=self._headers(headers),
            json_body=json_body,
            data=data,
            timeout_seconds=timeout_seconds,
        )
        _merge_response_cookies(self.cookies, response)
        return response

    def trpc_json(
        self,
        procedure: str,
        payload: dict[str, Any],
        *,
        referer: str,
    ) -> dict[str, Any]:
        response = self.request(
            "POST",
            f"/api/trpc/{procedure}",
            headers={
                "Content-Type": "application/json",
                "Origin": self.base_url,
                "Referer": f"{self.base_url}{referer}",
            },
            json_body={"json": payload},
        )
        response.raise_for_status()
        return response.json()["result"]["data"]["json"]

    def public_auth_headers(self) -> dict[str, str]:
        token = base64.b64encode(f"{self.public_key}:{self.secret_key}".encode("utf-8")).decode("ascii")
        return {"Authorization": f"Basic {token}"}

    def public_request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any | None = None,
        timeout_seconds: float = 30.0,
    ) -> httpx.Response:
        merged_headers = self.public_auth_headers()
        merged_headers.update(headers or {})
        return self.stack.request(
            method,
            f"{self.base_url}{path}",
            headers=merged_headers,
            json_body=json_body,
            timeout_seconds=timeout_seconds,
        )


@dataclass(slots=True)
class TaskcenterLiveRuntime:
    stack: BlackboxStack
    base_url: str
    container_name: str
    worker_container_name: str

    def request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any | None = None,
    ) -> httpx.Response:
        return self.stack.request(
            method,
            f"{self.base_url}{path}",
            headers=headers,
            json_body=json_body,
        )


@dataclass(slots=True)
class ClawclusterBridgeRuntime:
    stack: BlackboxStack
    base_url: str
    container_name: str

    def latest_dispatch(self) -> dict[str, Any]:
        response = self.stack.request("GET", f"{self.base_url}/api/v1/dispatches/latest")
        response.raise_for_status()
        return response.json()


@dataclass(slots=True)
class BlackboxStack:
    env_values: dict[str, str]

    def env(self, name: str) -> str:
        value = self.env_values.get(name)
        if value is None:
            raise KeyError(f"Missing required environment variable {name}")
        return value

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any | None = None,
        data: Any | None = None,
        follow_redirects: bool = True,
        timeout_seconds: float = 30.0,
    ) -> httpx.Response:
        logger.info("HTTP %s %s", method.upper(), url)
        response = httpx.request(
            method,
            url,
            headers=headers,
            json=json_body,
            data=data,
            follow_redirects=follow_redirects,
            timeout=timeout_seconds,
            trust_env=False,
            verify=False,
        )
        logger.info("HTTP %s %s -> %s", method.upper(), url, response.status_code)
        return response

    def docker_exec(
        self,
        container_name: str,
        command: str,
        *,
        shell: str = "/bin/sh",
        timeout_seconds: float = 60.0,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        logger.info("docker exec %s %s", container_name, command)
        completed = subprocess.run(
            ["docker", "exec", container_name, shell, "-lc", command],
            capture_output=True,
            check=False,
            cwd=ROOT_DIR,
            text=True,
            timeout=timeout_seconds,
        )
        logger.info(
            "docker exec %s finished rc=%s stdout=%s stderr=%s",
            container_name,
            completed.returncode,
            completed.stdout.strip()[:240],
            completed.stderr.strip()[:240],
        )
        if check and completed.returncode != 0:
            raise subprocess.CalledProcessError(
                completed.returncode,
                completed.args,
                output=completed.stdout,
                stderr=completed.stderr,
            )
        return completed

    def docker_python_http_json(
        self,
        container_name: str,
        url: str,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        json_body: Any | None = None,
        timeout_seconds: float = 60.0,
    ) -> tuple[int, Any]:
        payload = base64.b64encode(
            json.dumps(
                {
                    "method": method,
                    "url": url,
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
        print(json.dumps({{"status": response.status, "body": response.read().decode("utf-8")}}))
except urllib.error.HTTPError as exc:
    print(json.dumps({{"status": exc.code, "body": exc.read().decode("utf-8")}}))
PY"""
        completed = self.docker_exec(
            container_name,
            command,
            shell="/bin/bash",
            timeout_seconds=timeout_seconds,
        )
        payload_json = json.loads(completed.stdout.strip())
        return payload_json["status"], json.loads(payload_json["body"])

    def docker_wget(
        self,
        container_name: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 60.0,
    ) -> DockerWgetResult:
        header_flags = " ".join(
            shlex.quote(f"--header={key}: {value}") for key, value in (headers or {}).items()
        )
        command = f"wget -S -qO- {header_flags} {shlex.quote(url)}"
        completed = self.docker_exec(
            container_name,
            command,
            timeout_seconds=timeout_seconds,
            check=False,
        )

        status_code: int | None = None
        match = re.search(r"HTTP/\d\.\d (\d+)", completed.stderr)
        if match:
            status_code = int(match.group(1))

        return DockerWgetResult(
            status_code=status_code,
            stdout=completed.stdout,
            stderr=completed.stderr,
            returncode=completed.returncode,
        )

    def published_port(self, container_name: str, container_port: int) -> int:
        completed = subprocess.run(
            ["docker", "port", container_name, f"{container_port}/tcp"],
            capture_output=True,
            check=True,
            cwd=ROOT_DIR,
            text=True,
        )
        mapping = completed.stdout.strip()
        host_port = mapping.rsplit(":", 1)[-1]
        port = int(host_port)
        logger.info(
            "Resolved published port for container=%s internal_port=%s -> host_port=%s",
            container_name,
            container_port,
            port,
        )
        return port


@pytest.fixture(scope="session")
def blackbox_stack() -> BlackboxStack:
    _require_docker()
    env_values = _load_env_file(ROOT_DIR / ".env")
    _ensure_stack_running(
        env_values,
        stack_services=APP_STACK_SERVICES,
        required_containers=APP_REQUIRED_CONTAINERS,
        description="application black-box",
    )
    return BlackboxStack(env_values=env_values)


@pytest.fixture(scope="session")
def infra_stack() -> BlackboxStack:
    _require_docker()
    env_values = _load_env_file(ROOT_DIR / ".env")
    _ensure_stack_running(
        env_values,
        stack_services=INFRA_STACK_SERVICES,
        required_containers=INFRA_REQUIRED_CONTAINERS,
        description="infrastructure black-box",
    )
    return BlackboxStack(env_values=env_values)


@pytest.fixture(scope="session")
def nginx_upstream_stack(infra_stack: BlackboxStack) -> BlackboxStack:
    _ensure_stack_running(
        infra_stack.env_values,
        stack_services=NGINX_UPSTREAM_STACK_SERVICES,
        required_containers=NGINX_UPSTREAM_REQUIRED_CONTAINERS,
        description="nginx upstream black-box",
    )
    return infra_stack


@pytest.fixture(scope="session")
def nginx_blackbox_runtime(
    nginx_upstream_stack: BlackboxStack,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[NginxBlackboxRuntime]:
    domain = nginx_upstream_stack.env_values.get("DOMAIN", "localhost")
    host_port = _find_free_local_port()
    config_dir = tmp_path_factory.mktemp("nginx-blackbox")
    _render_nginx_blackbox_config(config_dir, domain=domain)
    _remove_container_if_exists(NGINX_BLACKBOX_CONTAINER)

    logger.info(
        "Starting isolated Nginx black-box container=%s for domain=%s using confs=%s",
        NGINX_BLACKBOX_CONTAINER,
        domain,
        ",".join(NGINX_BLACKBOX_CONF_FILES),
    )
    completed = subprocess.run(
        [
            "docker",
            "run",
            "--detach",
            "--name",
            NGINX_BLACKBOX_CONTAINER,
            "--network",
            NGINX_PUBLIC_NETWORK,
            "--publish",
            f"127.0.0.1:{host_port}:80",
            "--volume",
            f"{config_dir / 'nginx.conf'}:/etc/nginx/nginx.conf:ro",
            "--volume",
            f"{config_dir / 'conf.d'}:/etc/nginx/conf.d:ro",
            "--volume",
            f"{ROOT_DIR / 'services/nginx/ssl'}:/etc/nginx/ssl:ro",
            "nginx:1.29.5-alpine",
        ],
        capture_output=True,
        check=True,
        cwd=ROOT_DIR,
        text=True,
    )
    subprocess.run(
        [
            "docker",
            "network",
            "connect",
            NGINX_INTERNAL_NETWORK,
            NGINX_BLACKBOX_CONTAINER,
        ],
        capture_output=True,
        check=True,
        cwd=ROOT_DIR,
        text=True,
    )
    logger.info(
        "Isolated Nginx container started id_prefix=%s host_port=%s public_network=%s internal_network=%s",
        completed.stdout.strip()[:12],
        host_port,
        NGINX_PUBLIC_NETWORK,
        NGINX_INTERNAL_NETWORK,
    )
    _wait_for_container(NGINX_BLACKBOX_CONTAINER, timeout_seconds=120)

    runtime_stack = BlackboxStack(env_values=nginx_upstream_stack.env_values)
    runtime = NginxBlackboxRuntime(
        stack=runtime_stack,
        container_name=NGINX_BLACKBOX_CONTAINER,
        base_url=f"http://127.0.0.1:{host_port}",
    )
    _wait_for_http_ready(
        runtime_stack,
        f"{runtime.base_url}/health/readiness",
        headers={"Host": "litellm.localhost"},
    )
    logger.info("Isolated Nginx black-box runtime is reachable at %s", runtime.base_url)

    try:
        yield runtime
    finally:
        logger.info("Stopping isolated Nginx black-box container=%s", NGINX_BLACKBOX_CONTAINER)
        _remove_container_if_exists(NGINX_BLACKBOX_CONTAINER)


@contextmanager
def _taskcenter_live_runtime_context(
    *,
    blackbox_stack: BlackboxStack,
    hatchet_live_auth: HatchetLiveAuth,
    outline_authenticated_context: OutlineAuthenticatedContext,
    env_overrides: dict[str, str] | None = None,
    start_worker: bool = True,
) -> Iterator[TaskcenterLiveRuntime]:
    host_port = _find_free_local_port()
    api_container_name = f"echothink-taskcenter-live-{_random_suffix(6)}"
    worker_container_name = (
        f"echothink-taskcenter-live-worker-{_random_suffix(6)}" if start_worker else ""
    )
    database = _prepare_taskcenter_live_database(blackbox_stack.env_values)

    common_env = {
        "DATABASE_URL": database.database_url,
        "HATCHET_API_URL": "http://hatchet-dashboard:8080",
        "HATCHET_CLIENT_TOKEN": hatchet_live_auth.token,
        "HATCHET_CLIENT_SERVER_URL": "http://hatchet-dashboard:8080",
        "HATCHET_CLIENT_HOST_PORT": "hatchet-engine:7070",
        "HATCHET_CLIENT_TLS_STRATEGY": "none",
        "OUTLINE_URL": blackbox_stack.env("OUTLINE_URL"),
        "OUTLINE_INTERNAL_URL": OUTLINE_CONTAINER_URL,
        "OUTLINE_API_TOKEN": outline_authenticated_context.token,
        "RUNTIME_ENABLED": "false",
        "RUNTIME_EXECUTION_MODE": "hatchet",
        "SECRET_KEY": "taskcenter-blackbox-secret",
        "LOG_LEVEL": "INFO",
        "PYTHONUNBUFFERED": "1",
    }
    common_env.update(env_overrides or {})

    _run_docker_container(
        name=api_container_name,
        image=TASKCENTER_TEST_IMAGE,
        network=NGINX_PUBLIC_NETWORK,
        additional_networks=[NGINX_INTERNAL_NETWORK],
        env=common_env,
        publish_port=(host_port, 8000),
    )
    if start_worker:
        _run_docker_container(
            name=worker_container_name,
            image=TASKCENTER_TEST_IMAGE,
            network=NGINX_INTERNAL_NETWORK,
            env=common_env,
            command=["python", "worker.py"],
        )

    runtime = TaskcenterLiveRuntime(
        stack=blackbox_stack,
        base_url=f"http://127.0.0.1:{host_port}",
        container_name=api_container_name,
        worker_container_name=worker_container_name,
    )

    try:
        _wait_for_http_ready(
            blackbox_stack,
            f"{runtime.base_url}/health",
            headers={},
            timeout_seconds=60.0,
        )
        if start_worker:
            _wait_for_hatchet_workflow_registration(
                token=hatchet_live_auth.token,
                workflow_name="taskcenter-dispatch",
            )
        yield runtime
    finally:
        logger.info(
            "Stopping live Task Center API container=%s logs=%s",
            api_container_name,
            _docker_logs(api_container_name)[:1200],
        )
        _remove_container_if_exists(api_container_name)
        if start_worker:
            logger.info(
                "Stopping live Task Center worker container=%s logs=%s",
                worker_container_name,
                _docker_logs(worker_container_name)[:1200],
            )
            _remove_container_if_exists(worker_container_name)
        try:
            logger.info(
                "Dropping live Task Center database db_name=%s db_user=%s",
                database.db_name,
                database.db_user,
            )
            _destroy_taskcenter_live_database(
                blackbox_stack.env_values,
                database=database,
            )
        except Exception:
            logger.exception(
                "Failed to destroy live Task Center database db_name=%s db_user=%s",
                database.db_name,
                database.db_user,
            )


@pytest.fixture(scope="session")
def taskcenter_test_image() -> str:
    _require_docker()
    return _ensure_taskcenter_image_built()


@pytest.fixture
def hatchet_live_auth(blackbox_stack: BlackboxStack) -> HatchetLiveAuth:
    _reset_hatchet_admin_password(blackbox_stack.env_values)
    cookie = _hatchet_login_cookie()
    token = _hatchet_create_api_token(cookie, name=f"blackbox-{_random_suffix(6)}")
    logger.info("Issued live Hatchet API token for tenant=%s", HATCHET_TENANT_ID)
    return HatchetLiveAuth(
        stack=blackbox_stack,
        token=token,
        tenant_id=HATCHET_TENANT_ID,
    )


@pytest.fixture
def outline_authenticated_context(blackbox_stack: BlackboxStack) -> OutlineAuthenticatedContext:
    token, team_id, user_id, collection_id = _seed_outline_api_access(blackbox_stack.env_values)
    logger.info(
        "Seeded Outline API access team_id=%s user_id=%s collection_id=%s",
        team_id,
        user_id,
        collection_id,
    )
    return OutlineAuthenticatedContext(
        stack=blackbox_stack,
        base_url=OUTLINE_BASE_URL,
        headers=_outline_headers_for_auth(blackbox_stack.env_values, token),
        team_id=team_id,
        user_id=user_id,
        collection_id=collection_id,
        token=token,
    )


@pytest.fixture
def langfuse_live_context(blackbox_stack: BlackboxStack) -> Iterator[LangfuseLiveContext]:
    context = _bootstrap_langfuse_live_context(blackbox_stack)
    try:
        yield context
    finally:
        logger.info(
            "Cleaning up Langfuse live fixture organization_id=%s project_id=%s user_id=%s",
            context.organization_id,
            context.project_id,
            context.user_id,
        )
        _psql_admin(
            blackbox_stack.env_values,
            db_name="langfuse",
            sql=f"""
DELETE FROM organizations WHERE id = '{context.organization_id}';
DELETE FROM users WHERE id = '{context.user_id}';
""",
        )


@pytest.fixture
def hatchet_live_worker_runtime(
    blackbox_stack: BlackboxStack,
    hatchet_live_auth: HatchetLiveAuth,
    taskcenter_test_image: str,
) -> Iterator[HatchetLiveWorkerRuntime]:
    workflow_name = f"live-blackbox-{_random_suffix(8)}"
    worker_name = f"live-worker-{_random_suffix(6)}"
    container_name = f"echothink-hatchet-live-worker-{_random_suffix(6)}"
    script_path = ROOT_DIR / "tests" / "scripts" / "hatchet_live_worker.py"

    _run_docker_container(
        name=container_name,
        image=taskcenter_test_image,
        network=NGINX_INTERNAL_NETWORK,
        env={
            "HATCHET_CLIENT_TOKEN": hatchet_live_auth.token,
            "HATCHET_CLIENT_SERVER_URL": "http://hatchet-dashboard:8080",
            "HATCHET_CLIENT_HOST_PORT": "hatchet-engine:7070",
            "HATCHET_CLIENT_TLS_STRATEGY": "none",
            "HATCHET_CLIENT_TERMINATE_WORKER_AFTER_NUM_TASKS": "1",
            "HATCHET_WORKFLOW_NAME": workflow_name,
            "HATCHET_WORKER_NAME": worker_name,
            "PYTHONUNBUFFERED": "1",
        },
        command=["python", "/tmp/hatchet_live_worker.py"],
        volumes=[(script_path, "/tmp/hatchet_live_worker.py", "ro")],
    )

    try:
        _wait_for_hatchet_workflow_registration(
            token=hatchet_live_auth.token,
            workflow_name=workflow_name,
        )
        yield HatchetLiveWorkerRuntime(
            stack=blackbox_stack,
            auth=hatchet_live_auth,
            container_name=container_name,
            workflow_name=workflow_name,
            worker_name=worker_name,
        )
    finally:
        logger.info(
            "Stopping live Hatchet worker container=%s logs=%s",
            container_name,
            _docker_logs(container_name)[:1200],
        )
        _remove_container_if_exists(container_name)


@pytest.fixture
def hatchet_status_worker_runtime(
    blackbox_stack: BlackboxStack,
    hatchet_live_auth: HatchetLiveAuth,
    taskcenter_test_image: str,
) -> Iterator[HatchetStatusWorkerRuntime]:
    running_workflow_name = f"live-status-running-{_random_suffix(8)}"
    failing_workflow_name = f"live-status-failing-{_random_suffix(8)}"
    worker_name = f"status-worker-{_random_suffix(6)}"
    container_name = f"echothink-hatchet-status-worker-{_random_suffix(6)}"
    script_path = ROOT_DIR / "tests" / "scripts" / "hatchet_status_worker.py"

    _run_docker_container(
        name=container_name,
        image=taskcenter_test_image,
        network=NGINX_INTERNAL_NETWORK,
        env={
            "HATCHET_CLIENT_TOKEN": hatchet_live_auth.token,
            "HATCHET_CLIENT_SERVER_URL": "http://hatchet-dashboard:8080",
            "HATCHET_CLIENT_HOST_PORT": "hatchet-engine:7070",
            "HATCHET_CLIENT_TLS_STRATEGY": "none",
            "HATCHET_RUNNING_WORKFLOW_NAME": running_workflow_name,
            "HATCHET_FAILING_WORKFLOW_NAME": failing_workflow_name,
            "HATCHET_WORKER_NAME": worker_name,
            "HATCHET_RUNNING_SLEEP_SECONDS": "20",
            "PYTHONUNBUFFERED": "1",
        },
        command=["python", "/tmp/hatchet_status_worker.py"],
        volumes=[(script_path, "/tmp/hatchet_status_worker.py", "ro")],
    )

    try:
        _wait_for_hatchet_workflow_registration(
            token=hatchet_live_auth.token,
            workflow_name=running_workflow_name,
        )
        _wait_for_hatchet_workflow_registration(
            token=hatchet_live_auth.token,
            workflow_name=failing_workflow_name,
        )
        yield HatchetStatusWorkerRuntime(
            stack=blackbox_stack,
            auth=hatchet_live_auth,
            container_name=container_name,
            worker_name=worker_name,
            running_workflow_name=running_workflow_name,
            failing_workflow_name=failing_workflow_name,
        )
    finally:
        logger.info(
            "Stopping live Hatchet status worker container=%s logs=%s",
            container_name,
            _docker_logs(container_name)[:1200],
        )
        _remove_container_if_exists(container_name)


@pytest.fixture
def hatchet_advanced_worker_runtime(
    blackbox_stack: BlackboxStack,
    hatchet_live_auth: HatchetLiveAuth,
    taskcenter_test_image: str,
) -> Iterator[HatchetAdvancedWorkerRuntime]:
    multi_step_workflow_name = f"live-advanced-multi-{_random_suffix(8)}"
    retry_workflow_name = f"live-advanced-retry-{_random_suffix(8)}"
    timeout_workflow_name = f"live-advanced-timeout-{_random_suffix(8)}"
    cancel_workflow_name = f"live-advanced-cancel-{_random_suffix(8)}"
    worker_name = f"advanced-worker-{_random_suffix(6)}"
    container_name = f"echothink-hatchet-advanced-worker-{_random_suffix(6)}"
    script_path = ROOT_DIR / "tests" / "scripts" / "hatchet_advanced_worker.py"

    _run_docker_container(
        name=container_name,
        image=taskcenter_test_image,
        network=NGINX_INTERNAL_NETWORK,
        env={
            "HATCHET_CLIENT_TOKEN": hatchet_live_auth.token,
            "HATCHET_CLIENT_SERVER_URL": "http://hatchet-dashboard:8080",
            "HATCHET_CLIENT_HOST_PORT": "hatchet-engine:7070",
            "HATCHET_CLIENT_TLS_STRATEGY": "none",
            "HATCHET_MULTI_STEP_WORKFLOW_NAME": multi_step_workflow_name,
            "HATCHET_RETRY_WORKFLOW_NAME": retry_workflow_name,
            "HATCHET_TIMEOUT_WORKFLOW_NAME": timeout_workflow_name,
            "HATCHET_CANCEL_WORKFLOW_NAME": cancel_workflow_name,
            "HATCHET_TIMEOUT_EXECUTION_SECONDS": "2",
            "HATCHET_TIMEOUT_SLEEP_SECONDS": "8",
            "HATCHET_CANCEL_SLEEP_SECONDS": "20",
            "HATCHET_WORKER_NAME": worker_name,
            "PYTHONUNBUFFERED": "1",
        },
        command=["python", "/tmp/hatchet_advanced_worker.py"],
        volumes=[(script_path, "/tmp/hatchet_advanced_worker.py", "ro")],
    )

    try:
        for workflow_name in (
            multi_step_workflow_name,
            retry_workflow_name,
            timeout_workflow_name,
            cancel_workflow_name,
        ):
            _wait_for_hatchet_workflow_registration(
                token=hatchet_live_auth.token,
                workflow_name=workflow_name,
            )
        yield HatchetAdvancedWorkerRuntime(
            stack=blackbox_stack,
            auth=hatchet_live_auth,
            container_name=container_name,
            worker_name=worker_name,
            multi_step_workflow_name=multi_step_workflow_name,
            retry_workflow_name=retry_workflow_name,
            timeout_workflow_name=timeout_workflow_name,
            cancel_workflow_name=cancel_workflow_name,
        )
    finally:
        logger.info(
            "Stopping live Hatchet advanced worker container=%s logs=%s",
            container_name,
            _docker_logs(container_name)[:1200],
        )
        _remove_container_if_exists(container_name)


@pytest.fixture
def clawcluster_bridge_runtime(
    blackbox_stack: BlackboxStack,
    taskcenter_test_image: str,
) -> Iterator[ClawclusterBridgeRuntime]:
    container_name = f"echothink-clawcluster-bridge-{_random_suffix(6)}"
    host_port = _find_free_local_port()
    script_path = ROOT_DIR / "tests" / "scripts" / "clawcluster_bridge.py"

    _run_docker_container(
        name=container_name,
        image=taskcenter_test_image,
        network=NGINX_PUBLIC_NETWORK,
        env={"PYTHONUNBUFFERED": "1"},
        command=["python", "/tmp/clawcluster_bridge.py"],
        publish_port=(host_port, 8080),
        volumes=[(script_path, "/tmp/clawcluster_bridge.py", "ro")],
    )
    logger.info(
        "Connecting live ClawCluster bridge container=%s to internal network=%s alias=%s",
        container_name,
        NGINX_INTERNAL_NETWORK,
        CLAWCLUSTER_BRIDGE_ALIAS,
    )
    subprocess.run(
        [
            "docker",
            "network",
            "connect",
            "--alias",
            CLAWCLUSTER_BRIDGE_ALIAS,
            NGINX_INTERNAL_NETWORK,
            container_name,
        ],
        capture_output=True,
        check=True,
        cwd=ROOT_DIR,
        text=True,
    )

    runtime = ClawclusterBridgeRuntime(
        stack=blackbox_stack,
        base_url=f"http://127.0.0.1:{host_port}",
        container_name=container_name,
    )

    try:
        _wait_for_http_ready(
            blackbox_stack,
            f"{runtime.base_url}/health",
            headers={},
            timeout_seconds=30.0,
        )
        yield runtime
    finally:
        logger.info(
            "Stopping live ClawCluster bridge container=%s logs=%s",
            container_name,
            _docker_logs(container_name)[:1200],
        )
        _remove_container_if_exists(container_name)


@pytest.fixture
def taskcenter_live_runtime(
    blackbox_stack: BlackboxStack,
    hatchet_live_auth: HatchetLiveAuth,
    outline_authenticated_context: OutlineAuthenticatedContext,
    taskcenter_test_image: str,
) -> Iterator[TaskcenterLiveRuntime]:
    _ = taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
    ) as runtime:
        yield runtime


@pytest.fixture
def taskcenter_live_auto_intake_runtime(
    blackbox_stack: BlackboxStack,
    hatchet_live_auth: HatchetLiveAuth,
    outline_authenticated_context: OutlineAuthenticatedContext,
    taskcenter_test_image: str,
) -> Iterator[TaskcenterLiveRuntime]:
    _ = taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
        env_overrides={"AUTO_INTAKE_ENABLED": "true"},
    ) as runtime:
        yield runtime


@pytest.fixture
def taskcenter_live_auto_project_graphiti_runtime(
    blackbox_stack: BlackboxStack,
    hatchet_live_auth: HatchetLiveAuth,
    outline_authenticated_context: OutlineAuthenticatedContext,
    taskcenter_test_image: str,
) -> Iterator[TaskcenterLiveRuntime]:
    _ = taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
        env_overrides={"AUTO_PROJECT_GRAPHITI": "true"},
    ) as runtime:
        yield runtime


@pytest.fixture
def taskcenter_live_clawcluster_runtime(
    blackbox_stack: BlackboxStack,
    hatchet_live_auth: HatchetLiveAuth,
    outline_authenticated_context: OutlineAuthenticatedContext,
    clawcluster_bridge_runtime: ClawclusterBridgeRuntime,
    taskcenter_test_image: str,
) -> Iterator[TaskcenterLiveRuntime]:
    _ = clawcluster_bridge_runtime
    _ = taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
        env_overrides={
            "CLAWCLUSTER_BRIDGE_URL": f"http://{CLAWCLUSTER_BRIDGE_ALIAS}:8080/api/v1/dispatches",
        },
    ) as runtime:
        yield runtime
