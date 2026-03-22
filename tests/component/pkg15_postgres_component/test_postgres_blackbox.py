import logging
import shlex

import pytest


logger = logging.getLogger("tests.postgres_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def _psql(infra_stack, database: str, sql: str, *, user: str = "postgres", password: str | None = None) -> list[str]:
    resolved_password = password if password is not None else infra_stack.env("POSTGRES_PASSWORD")
    command = (
        f"PGPASSWORD={shlex.quote(resolved_password)} "
        f'psql "postgresql://{user}@localhost:5432/{database}" '
        f"-Atqc {shlex.quote(sql)}"
    )
    completed = infra_stack.docker_exec(
        "echothink-postgres",
        command,
        shell="/bin/bash",
    )
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


def test_postgres_runtime_is_ready_and_exposes_expected_cluster_settings(infra_stack) -> None:
    logger.info("Querying the running PostgreSQL cluster for version and key runtime settings")

    rows = _psql(
        infra_stack,
        "postgres",
        "SELECT version(); SHOW wal_level; SHOW shared_preload_libraries;",
    )
    logger.info("PostgreSQL runtime probe returned rows=%s", rows)

    assert rows[0].startswith("PostgreSQL 16.")
    assert rows[1] == "logical"
    assert "pg_stat_statements" in rows[2]


def test_postgres_service_databases_roles_and_outline_connection_are_available(infra_stack) -> None:
    logger.info("Checking service databases, service roles, and direct Outline DB access")

    database_rows = _psql(
        infra_stack,
        "postgres",
        """
        SELECT datname
        FROM pg_database
        WHERE datname IN ('supabase', '_supabase', 'hatchet', 'langfuse', 'n8n', 'dify', 'outline', 'litellm', 'gitlab', 'taskcenter')
        ORDER BY datname;
        """,
    )
    role_rows = _psql(
        infra_stack,
        "postgres",
        """
        SELECT rolname
        FROM pg_roles
        WHERE rolname IN ('outline_user', 'hatchet_user', 'langfuse_user', 'n8n_user', 'dify_user', 'litellm_user', 'gitlab_user', 'taskcenter_user')
        ORDER BY rolname;
        """,
    )
    outline_rows = _psql(
        infra_stack,
        "outline",
        """
        SELECT current_database();
        SELECT current_user;
        SELECT extname
        FROM pg_extension
        WHERE extname IN ('vector', 'pg_trgm', 'uuid-ossp')
        ORDER BY extname;
        """,
        user="outline_user",
        password=infra_stack.env("OUTLINE_DB_PASSWORD"),
    )
    logger.info(
        "PostgreSQL service inventory databases=%s roles=%s outline_rows=%s",
        database_rows,
        role_rows,
        outline_rows,
    )

    assert database_rows == [
        "_supabase",
        "dify",
        "gitlab",
        "hatchet",
        "langfuse",
        "litellm",
        "n8n",
        "outline",
        "supabase",
    ]
    assert role_rows == [
        "dify_user",
        "gitlab_user",
        "hatchet_user",
        "langfuse_user",
        "litellm_user",
        "n8n_user",
        "outline_user",
        "taskcenter_user",
    ]
    assert outline_rows == [
        "outline",
        "outline_user",
        "pg_trgm",
        "uuid-ossp",
        "vector",
    ]
