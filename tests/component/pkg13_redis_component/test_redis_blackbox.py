import logging
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.redis_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def test_redis_is_alive_and_uses_the_expected_cache_configuration(infra_stack) -> None:
    logger.info("Pinging Redis and checking the configured eviction/persistence policy")

    completed = infra_stack.docker_exec(
        "echothink-redis",
        """
        redis-cli --raw ping &&
        redis-cli --raw config get maxmemory-policy &&
        redis-cli --raw config get appendonly
        """,
        shell="/bin/sh",
    )
    output_lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    logger.info("Redis configuration probe returned lines=%s", output_lines)

    assert output_lines[0] == "PONG"
    assert output_lines[1:3] == ["maxmemory-policy", "allkeys-lru"]
    assert output_lines[3:5] == ["appendonly", "no"]


def test_redis_supports_simple_key_value_roundtrip(infra_stack) -> None:
    key = f"blackbox:redis:{uuid4().hex[:12]}"
    value = "redis-blackbox-ok"
    logger.info("Writing and reading Redis key=%s", key)

    completed = infra_stack.docker_exec(
        "echothink-redis",
        f"""
        redis-cli set {key} {value} EX 60 >/dev/null &&
        redis-cli --raw get {key} &&
        redis-cli del {key} >/dev/null
        """,
        shell="/bin/sh",
    )
    logger.info("Redis get returned value=%s", completed.stdout.strip())

    assert completed.stdout.strip() == value
