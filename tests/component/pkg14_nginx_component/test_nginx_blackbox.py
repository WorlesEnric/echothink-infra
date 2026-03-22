import logging

import pytest


logger = logging.getLogger("tests.nginx_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def _proxy_headers(host: str) -> dict[str, str]:
    return {
        "Host": host,
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Ssl": "on",
    }


def test_nginx_routes_outline_and_litellm_hostnames_to_their_backends(nginx_blackbox_runtime) -> None:
    logger.info(
        "Calling isolated Nginx runtime at base_url=%s with Outline and LiteLLM host headers",
        nginx_blackbox_runtime.base_url,
    )

    outline_response = nginx_blackbox_runtime.stack.request(
        "GET",
        f"{nginx_blackbox_runtime.base_url}/",
        headers=_proxy_headers("outline.localhost"),
    )
    litellm_response = nginx_blackbox_runtime.stack.request(
        "GET",
        f"{nginx_blackbox_runtime.base_url}/health/readiness",
        headers=_proxy_headers("litellm.localhost"),
    )
    logger.info(
        "Isolated Nginx routed outline_status=%s litellm_status=%s outline_len=%s litellm_len=%s",
        outline_response.status_code,
        litellm_response.status_code,
        len(outline_response.text),
        len(litellm_response.text),
    )

    assert outline_response.status_code == 200
    assert "Outline" in outline_response.text
    assert litellm_response.status_code == 200


def test_nginx_routes_minio_console_and_s3_api_hostnames(nginx_blackbox_runtime) -> None:
    logger.info(
        "Calling isolated Nginx runtime at base_url=%s with MinIO console and S3 API host headers",
        nginx_blackbox_runtime.base_url,
    )

    console_response = nginx_blackbox_runtime.stack.request(
        "GET",
        f"{nginx_blackbox_runtime.base_url}/",
        headers=_proxy_headers("minio.localhost"),
    )
    s3_health_response = nginx_blackbox_runtime.stack.request(
        "GET",
        f"{nginx_blackbox_runtime.base_url}/minio/health/live",
        headers=_proxy_headers("s3.localhost"),
    )
    logger.info(
        "Isolated Nginx routed minio_console_status=%s s3_health_status=%s console_len=%s s3_body=%s",
        console_response.status_code,
        s3_health_response.status_code,
        len(console_response.text),
        s3_health_response.text.strip()[:120],
    )

    assert console_response.status_code == 200
    assert "MinIO" in console_response.text
    assert s3_health_response.status_code == 200
