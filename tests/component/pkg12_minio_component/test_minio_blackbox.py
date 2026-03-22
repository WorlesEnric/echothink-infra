import logging
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.minio_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def test_minio_api_and_console_are_reachable_inside_the_runtime_container(infra_stack) -> None:
    logger.info("Checking MinIO readiness and admin surface directly inside the MinIO container")

    completed = infra_stack.docker_exec(
        "echothink-minio",
        """
        mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null &&
        mc ready local &&
        mc admin info local
        """,
        shell="/bin/bash",
    )
    logger.info(
        "MinIO readiness/admin probe rc=%s output=%s",
        completed.returncode,
        completed.stdout.strip()[:240],
    )

    assert completed.returncode == 0
    assert "The cluster 'local' is ready" in completed.stdout
    assert "localhost:9000" in completed.stdout


def test_minio_supports_authenticated_bucket_and_object_roundtrip(infra_stack) -> None:
    bucket_name = f"blackbox-minio-{uuid4().hex[:12]}"
    object_name = "health.txt"
    object_body = "minio-blackbox-ok"
    logger.info("Creating an ephemeral MinIO bucket=%s and round-tripping a small object", bucket_name)

    completed = infra_stack.docker_exec(
        "echothink-minio",
        f"""
        mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null &&
        mc mb --ignore-existing local/{bucket_name} >/dev/null &&
        printf '{object_body}' | mc pipe local/{bucket_name}/{object_name} >/dev/null &&
        mc cat local/{bucket_name}/{object_name}
        """,
        shell="/bin/bash",
    )
    logger.info("MinIO object roundtrip returned body=%s", completed.stdout.strip())

    assert completed.stdout.strip() == object_body
