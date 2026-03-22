import logging

import pytest
from psycopg import Connection


logger = logging.getLogger("tests.postgres_contract")
pytestmark = [pytest.mark.contract, pytest.mark.infra]


def test_taskcenter_extensions_are_available(psycopg_connection: Connection) -> None:
    logger.info("Validating required PostgreSQL extensions for taskcenter")
    with psycopg_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT extname
            FROM pg_extension
            WHERE extname IN ('pg_trgm', 'uuid-ossp')
            ORDER BY extname
            """
        )
        extensions = [row[0] for row in cursor.fetchall()]

    logger.info("Observed extensions: %s", extensions)
    assert extensions == ["pg_trgm", "uuid-ossp"]


def test_taskcenter_core_schema_objects_exist(psycopg_connection: Connection) -> None:
    logger.info("Validating taskcenter schema tables, indexes, and enums")
    expected_tables = {
        "actors",
        "dispatch_attempts",
        "dispatches",
        "entities",
        "entity_aliases",
        "entity_observations",
        "events",
        "task_edges",
        "tasks",
    }
    expected_indexes = {
        "entity_aliases_alias_value_trgm_idx",
        "entity_observations_observed_name_trgm_idx",
        "tasks_workspace_id_state_idx",
    }

    with psycopg_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'taskcenter'
            """
        )
        tables = {row[0] for row in cursor.fetchall()}

        cursor.execute(
            """
            SELECT indexname
            FROM pg_indexes
            WHERE schemaname = 'taskcenter'
            """
        )
        indexes = {row[0] for row in cursor.fetchall()}

        cursor.execute(
            """
            SELECT type_def.typname
            FROM pg_type AS type_def
            JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
            WHERE namespace_def.nspname = 'taskcenter'
              AND type_def.typname IN ('task_state', 'dispatch_target', 'ontology_type')
            ORDER BY type_def.typname
            """
        )
        enum_names = [row[0] for row in cursor.fetchall()]

    logger.info("Observed %s tables, %s indexes, enums=%s", len(tables), len(indexes), enum_names)
    assert expected_tables.issubset(tables)
    assert expected_indexes.issubset(indexes)
    assert enum_names == ["dispatch_target", "ontology_type", "task_state"]
