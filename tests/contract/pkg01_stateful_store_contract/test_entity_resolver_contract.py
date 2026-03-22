import logging
from uuid import uuid4

import pytest

from app.services.entity_resolver import EntityResolver
from tests.fixtures.factories import create_alias, create_entity, create_observation


logger = logging.getLogger("tests.entity_resolver_contract")
pytestmark = [pytest.mark.contract, pytest.mark.infra]


@pytest.mark.asyncio
async def test_entity_resolver_matches_existing_entity_by_compound_locator(db_session) -> None:
    workspace_id = uuid4()
    logger.info("Preparing existing issue entity with compound locator project+iid")
    entity = await create_entity(
        db_session,
        workspace_id=workspace_id,
        ontology_type="issue",
        canonical_name="Sync Outline Docs",
    )
    await create_observation(
        db_session,
        entity_id=entity.id,
        source_component="gitlab",
        source_object_type="issue",
        source_native_id=None,
        observed_name="Sync Outline Docs",
        locator_json={"project": "echothink/docs", "iid": 42},
    )
    await db_session.commit()

    logger.info("Resolving a new observation that should match by compound locator")
    resolved, is_new = await EntityResolver(db_session).resolve(
        workspace_id=workspace_id,
        source_component="gitlab",
        source_object_type="issue",
        source_native_id=None,
        display_name="Sync Outline Documentation",
        secondary_identifiers={"project": "echothink/docs", "iid": 42},
        ontology_type="issue",
    )

    logger.info("Resolved entity_id=%s is_new=%s", resolved.id, is_new)
    assert resolved.id == entity.id
    assert is_new is False


@pytest.mark.asyncio
async def test_entity_resolver_uses_pg_trgm_fuzzy_lookup_for_aliases(db_session) -> None:
    workspace_id = uuid4()
    logger.info("Preparing document entity with alias for pg_trgm fuzzy lookup")
    entity = await create_entity(
        db_session,
        workspace_id=workspace_id,
        ontology_type="document",
        canonical_name="Task Center Outline",
    )
    await create_alias(
        db_session,
        entity_id=entity.id,
        alias_value="task center outline",
        source_component="outline",
        is_primary=True,
    )
    await db_session.commit()

    logger.info("Resolving a near-match document title that should hit trigram search")
    resolved, is_new = await EntityResolver(db_session).resolve(
        workspace_id=workspace_id,
        source_component="outline",
        source_object_type="document",
        source_native_id=None,
        display_name="Task Center Outlines",
        secondary_identifiers={},
        ontology_type="document",
    )

    logger.info("Resolved entity_id=%s is_new=%s", resolved.id, is_new)
    assert resolved.id == entity.id
    assert is_new is False
