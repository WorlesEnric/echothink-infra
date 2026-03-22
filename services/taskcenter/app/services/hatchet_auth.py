from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

import httpx

from ..config import settings


_JWT_PATTERN = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
_DATABASE_CONFIG_PATH = Path("/hatchet/config/database.yaml")
_DEFAULT_ADMIN_EMAIL = "admin@example.com"
_DEFAULT_ADMIN_PASSWORD = "Admin123!!"
_DEFAULT_TENANT_ID = "707d0855-80ab-4e1f-a156-f1c4546cbf52"


def _looks_like_jwt(token: str | None) -> bool:
    return bool(token and _JWT_PATTERN.fullmatch(token.strip()))


def _extract_config_value(config_text: str, key: str) -> str | None:
    match = re.search(rf"^\s*{re.escape(key)}:\s*(.+?)\s*$", config_text, flags=re.MULTILINE)
    if match is None:
        return None
    return match.group(1).strip().strip("'\"")


def _bootstrap_credentials() -> tuple[str, str, str]:
    if _DATABASE_CONFIG_PATH.exists():
        config_text = _DATABASE_CONFIG_PATH.read_text(encoding="utf-8")
        admin_email = _extract_config_value(config_text, "adminEmail") or _DEFAULT_ADMIN_EMAIL
        admin_password = _extract_config_value(config_text, "adminPassword") or _DEFAULT_ADMIN_PASSWORD
        tenant_id = _extract_config_value(config_text, "defaultTenantId") or _DEFAULT_TENANT_ID
        return admin_email, admin_password, tenant_id

    return _DEFAULT_ADMIN_EMAIL, _DEFAULT_ADMIN_PASSWORD, _DEFAULT_TENANT_ID


def _session_cookie(response: httpx.Response) -> str:
    header = response.headers.get("set-cookie", "")
    match = re.search(r"hatchet=([^;]+);", header)
    if match is None:
        raise RuntimeError("Hatchet login did not return a session cookie")
    return match.group(1)


@lru_cache(maxsize=1)
def resolve_hatchet_client_token() -> str:
    configured_token = settings.HATCHET_CLIENT_TOKEN.strip()
    if _looks_like_jwt(configured_token):
        return configured_token

    admin_email, admin_password, tenant_id = _bootstrap_credentials()
    base_url = settings.HATCHET_API_URL.rstrip("/")
    token_name = f"taskcenter-runtime-{os.getpid()}"

    with httpx.Client(timeout=15.0) as client:
        login_response = client.post(
            f"{base_url}/api/v1/users/login",
            json={"email": admin_email, "password": admin_password},
        )
        login_response.raise_for_status()
        cookie = _session_cookie(login_response)

        token_response = client.post(
            f"{base_url}/api/v1/tenants/{tenant_id}/api-tokens",
            json={"name": token_name},
            headers={"Cookie": f"hatchet={cookie}"},
        )
        token_response.raise_for_status()
        token = str(token_response.json().get("token") or "").strip()

    if not _looks_like_jwt(token):
        raise RuntimeError("Hatchet API token bootstrap did not return a JWT token")

    return token


def prepare_hatchet_sdk_environment() -> None:
    os.environ.setdefault("HATCHET_CLIENT_SERVER_URL", settings.HATCHET_API_URL.rstrip("/"))
    os.environ.setdefault("HATCHET_CLIENT_HOST_PORT", "hatchet-engine:7070")
    os.environ.setdefault("HATCHET_CLIENT_TLS_STRATEGY", "none")
    os.environ["HATCHET_CLIENT_TOKEN"] = resolve_hatchet_client_token()
