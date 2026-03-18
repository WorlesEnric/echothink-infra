from __future__ import annotations

import logging
import os
import subprocess
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from psycopg import connect
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")

from testcontainers.postgres import PostgresContainer


ROOT_DIR = Path(__file__).resolve().parents[2]
TASKCENTER_DIR = ROOT_DIR / "services" / "taskcenter"
MIGRATION_PATH = TASKCENTER_DIR / "migrations" / "001_initial_schema.sql"
logger = logging.getLogger("tests.taskcenter")


def _require_docker() -> None:
    try:
        logger.info("Checking Docker daemon availability")
        subprocess.run(
            ["docker", "info"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        logger.info("Docker daemon is available")
    except Exception as error:  # pragma: no cover - only hit on misconfigured hosts
        pytest.skip(f"Docker is required for infra tests: {error}")


def _normalize_sync_dsn(raw_dsn: str) -> str:
    prefix_map = {
        "postgresql+psycopg2://": "postgresql://",
        "postgresql+psycopg://": "postgresql://",
    }
    for source_prefix, target_prefix in prefix_map.items():
        if raw_dsn.startswith(source_prefix):
            return raw_dsn.replace(source_prefix, target_prefix, 1)
    return raw_dsn


def _to_asyncpg_dsn(sync_dsn: str) -> str:
    return sync_dsn.replace("postgresql://", "postgresql+asyncpg://", 1)


def _reset_taskcenter_schema(sync_dsn: str) -> None:
    logger.info("Resetting taskcenter schema using migration %s", MIGRATION_PATH.name)
    migration_sql = MIGRATION_PATH.read_text(encoding="utf-8")
    with connect(sync_dsn, autocommit=True) as connection:
        with connection.cursor() as cursor:
            cursor.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp";')
            cursor.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm;")
            cursor.execute("DROP SCHEMA IF EXISTS taskcenter CASCADE;")
            cursor.execute("CREATE SCHEMA IF NOT EXISTS taskcenter;")
            cursor.execute(migration_sql)
    logger.info("Taskcenter schema reset complete")


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    _require_docker()

    container = PostgresContainer(
        "echothink-postgres:latest",
        username="taskcenter_user",
        password="password",
        dbname="taskcenter_test",
    )
    logger.info("Starting PostgreSQL test container from echothink-postgres:latest")
    container.start()
    logger.info("PostgreSQL test container started")
    try:
        yield container
    finally:
        logger.info("Stopping PostgreSQL test container")
        container.stop()


@pytest.fixture(scope="session")
def taskcenter_sync_dsn(postgres_container: PostgresContainer) -> str:
    sync_dsn = _normalize_sync_dsn(postgres_container.get_connection_url())
    logger.info("Resolved sync DSN for test database: %s", sync_dsn)
    return sync_dsn


@pytest.fixture
def prepared_taskcenter_db(taskcenter_sync_dsn: str) -> str:
    _reset_taskcenter_schema(taskcenter_sync_dsn)
    return taskcenter_sync_dsn


@pytest.fixture
def psycopg_connection(prepared_taskcenter_db: str):
    logger.info("Opening psycopg connection for schema contract assertions")
    with connect(prepared_taskcenter_db) as connection:
        yield connection
    logger.info("Closed psycopg connection")


@pytest_asyncio.fixture
async def taskcenter_database(prepared_taskcenter_db: str) -> AsyncIterator[dict[str, Any]]:
    logger.info("Creating SQLAlchemy async engine for %s", prepared_taskcenter_db)
    engine = create_async_engine(_to_asyncpg_dsn(prepared_taskcenter_db), future=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        yield {
            "engine": engine,
            "session_factory": session_factory,
            "sync_dsn": prepared_taskcenter_db,
        }
    finally:
        logger.info("Disposing SQLAlchemy async engine")
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(taskcenter_database: dict[str, Any]) -> AsyncIterator[AsyncSession]:
    session_factory = taskcenter_database["session_factory"]
    logger.info("Opening async database session")
    async with session_factory() as session:
        try:
            yield session
        finally:
            logger.info("Rolling back leftover state and closing async database session")
            await session.rollback()


@pytest_asyncio.fixture
async def taskcenter_app(taskcenter_database: dict[str, Any]):
    from app import database as database_module
    from app.api import health as health_module
    from app.main import app

    engine: AsyncEngine = taskcenter_database["engine"]
    session_factory = taskcenter_database["session_factory"]
    logger.info("Bootstrapping FastAPI app with test database overrides")

    async def override_get_session():
        async with session_factory() as session:
            yield session

    original_health_engine = health_module.engine
    health_module.engine = engine
    app.dependency_overrides[database_module.get_session] = override_get_session

    try:
        yield app
    finally:
        logger.info("Clearing FastAPI dependency overrides")
        app.dependency_overrides.clear()
        health_module.engine = original_health_engine


@pytest_asyncio.fixture
async def async_client(taskcenter_app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=taskcenter_app)
    logger.info("Starting ASGI lifespan manager and async test client")
    async with LifespanManager(taskcenter_app):
        async with AsyncClient(
            transport=transport,
            base_url="http://testserver",
            follow_redirects=True,
        ) as client:
            yield client
    logger.info("Async test client closed")
