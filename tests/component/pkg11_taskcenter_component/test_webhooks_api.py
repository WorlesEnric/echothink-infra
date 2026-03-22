import logging
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.models.entities import Entity, EntityAlias, EntityObservation
from app.models.events import Event, EventEntity
from tests.fixtures.factories import create_dispatch, create_task


logger = logging.getLogger("tests.webhooks_api")
pytestmark = [pytest.mark.component, pytest.mark.infra]


@pytest.mark.asyncio
async def test_outline_webhook_persists_event_entity_and_alias(async_client, db_session) -> None:
    workspace_id = uuid4()
    logger.info("Posting Outline webhook to Taskcenter API")
    response = await async_client.post(
        "/api/v1/webhooks/outline",
        json={
            "event": "documents.update",
            "teamId": str(workspace_id),
            "actorId": "user-42",
            "model": {
                "id": "doc-123",
                "title": "Architecture Notes",
                "urlId": "architecture-notes",
                "collectionId": "collection-9",
                "url": "https://outline.local/doc-123",
                "updatedAt": "2026-03-18T09:30:00Z",
            },
        },
    )

    assert response.status_code == 200
    event_ids = response.json()
    assert len(event_ids) == 1

    event_id = UUID(event_ids[0])
    logger.info("Webhook produced event_id=%s; fetching events, entities, and event detail", event_id)
    events_response = await async_client.get("/api/v1/events", params={"workspace_id": str(workspace_id)})
    entities_response = await async_client.get("/api/v1/entities", params={"workspace_id": str(workspace_id)})
    event_detail_response = await async_client.get(f"/api/v1/events/{event_id}")

    assert events_response.status_code == 200
    assert len(events_response.json()) == 1
    assert entities_response.status_code == 200
    assert len(entities_response.json()) == 1
    assert event_detail_response.status_code == 200
    assert len(event_detail_response.json()["entities"]) == 1

    event = (
        await db_session.execute(select(Event).where(Event.id == event_id))
    ).scalar_one()
    entity = (
        await db_session.execute(select(Entity).where(Entity.workspace_id == workspace_id))
    ).scalar_one()
    alias = (
        await db_session.execute(select(EntityAlias).where(EntityAlias.entity_id == entity.id))
    ).scalar_one()
    observation = (
        await db_session.execute(select(EntityObservation).where(EntityObservation.entity_id == entity.id))
    ).scalar_one()
    event_entity = (
        await db_session.execute(select(EventEntity).where(EventEntity.event_id == event_id))
    ).scalar_one()

    logger.info(
        "Persisted event_id=%s entity_id=%s alias=%s locator=%s",
        event.id,
        entity.id,
        alias.alias_value,
        observation.locator_json,
    )
    assert event.source_component == "outline"
    assert event.source_object_type == "document"
    assert entity.ontology_type == "document"
    assert entity.canonical_name == "Architecture Notes"
    assert alias.alias_value == "architecture notes"
    assert observation.source_native_id == "doc-123"
    assert observation.locator_json == {"slug": "architecture-notes", "collection_id": "collection-9"}
    assert event_entity.entity_id == entity.id


@pytest.mark.asyncio
async def test_ingest_event_reuses_existing_entity_for_same_source_native_id(async_client, db_session) -> None:
    workspace_id = uuid4()
    first_payload = {
        "source_component": "gitlab",
        "source_object_type": "issue",
        "event_type": "created",
        "workspace_id": str(workspace_id),
        "actor_ref": "alice",
        "source_native_id": "issue-100",
        "display_name": "Initial issue title",
        "secondary_identifiers_json": {"project": "echothink/docs", "iid": 100},
        "payload_json": {"priority": "high"},
        "observed_at": "2026-03-18T09:30:00Z",
    }
    second_payload = {
        **first_payload,
        "event_type": "updated",
        "display_name": "Refined issue title",
        "payload_json": {"priority": "critical"},
        "observed_at": "2026-03-18T10:00:00Z",
    }

    logger.info("Posting first and second GitLab observations with the same source_native_id")
    first_response = await async_client.post("/api/v1/events/ingest", json=first_payload)
    second_response = await async_client.post("/api/v1/events/ingest", json=second_payload)

    assert first_response.status_code == 201
    assert second_response.status_code == 201

    entities = (
        await db_session.execute(select(Entity).where(Entity.workspace_id == workspace_id))
    ).scalars().all()
    observations = (
        await db_session.execute(select(EntityObservation).join(Entity).where(Entity.workspace_id == workspace_id))
    ).scalars().all()
    aliases = (
        await db_session.execute(select(EntityAlias).join(Entity).where(Entity.workspace_id == workspace_id))
    ).scalars().all()
    events = (
        await db_session.execute(select(Event).where(Event.workspace_id == workspace_id))
    ).scalars().all()

    logger.info(
        "Entity reuse results: entities=%s observations=%s aliases=%s events=%s",
        len(entities),
        len(observations),
        len(aliases),
        len(events),
    )
    assert len(entities) == 1
    assert len(observations) == 1
    assert len(events) == 2
    assert {alias.alias_value for alias in aliases} == {"initial issue title", "refined issue title"}
    assert observations[0].source_native_id == "issue-100"
    assert observations[0].observed_name == "Refined issue title"


@pytest.mark.clawcluster
@pytest.mark.asyncio
async def test_clawcluster_webhook_marks_matching_dispatch_succeeded(async_client, db_session) -> None:
    workspace_id = uuid4()
    logger.info("Creating an in-flight clawcluster dispatch waiting for completion callback")
    task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Run agent synthesis",
        state="running",
    )
    dispatch = await create_dispatch(
        db_session,
        task_id=task.id,
        workspace_id=workspace_id,
        target="clawcluster",
        execution_family="agent",
        state="running",
    )
    await db_session.commit()

    logger.info("Posting clawcluster completion webhook for dispatch_id=%s", dispatch.id)
    response = await async_client.post(
        "/api/v1/webhooks/clawcluster",
        json={
            "event_type": "task_run.completed",
            "dispatch_id": str(dispatch.id),
            "task_run_id": "run-123",
            "workspace_id": str(workspace_id),
            "timestamp": "2026-03-19T10:15:00Z",
            "result": {"status": "ok", "artifacts": 1},
        },
    )

    assert response.status_code == 200
    assert len(response.json()) == 1

    await db_session.refresh(dispatch)
    await db_session.refresh(task)

    logger.info(
        "After clawcluster webhook dispatch_state=%s task_state=%s",
        dispatch.state,
        task.state,
    )
    assert dispatch.state == "succeeded"
    assert task.state == "succeeded"


@pytest.mark.asyncio
async def test_outline_webhook_marks_matching_dispatch_succeeded_and_rolls_up_parent(async_client, db_session) -> None:
    workspace_id = uuid4()
    logger.info("Creating a parent task and active outline execution child awaiting webhook confirmation")
    parent_task = await create_task(
        db_session,
        workspace_id=workspace_id,
        title="Update local Outline document",
        task_type="outline.document.update",
        state="running",
    )
    child_task = await create_task(
        db_session,
        workspace_id=workspace_id,
        parent_task_id=parent_task.id,
        title="Write Outline document update",
        task_type="outline.document.update.execute",
        assigned_execution_family="outline",
        state="running",
        context_json={"document_id": "doc-123", "action": "documents.update"},
    )
    dispatch = await create_dispatch(
        db_session,
        task_id=child_task.id,
        workspace_id=workspace_id,
        target="hatchet",
        execution_family="outline",
        state="running",
        payload_json={"context": {"document_id": "doc-123", "action": "documents.update"}},
    )
    await db_session.commit()

    logger.info("Posting Outline documents.update webhook to close the active child task")
    response = await async_client.post(
        "/api/v1/webhooks/outline",
        json={
            "event": "documents.update",
            "teamId": str(workspace_id),
            "actorId": "user-42",
            "model": {
                "id": "doc-123",
                "title": "Architecture Notes",
                "urlId": "architecture-notes",
                "collectionId": "collection-9",
                "url": "https://outline.local/doc-123",
                "updatedAt": "2026-03-19T10:30:00Z",
            },
        },
    )

    assert response.status_code == 200
    assert len(response.json()) == 1

    await db_session.refresh(dispatch)
    await db_session.refresh(child_task)
    await db_session.refresh(parent_task)

    logger.info(
        "After Outline webhook parent_state=%s child_state=%s dispatch_state=%s",
        parent_task.state,
        child_task.state,
        dispatch.state,
    )
    assert dispatch.state == "succeeded"
    assert child_task.state == "succeeded"
    assert parent_task.state == "succeeded"
