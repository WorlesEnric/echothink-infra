import logging
import time
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.taskcenter_graphiti_runtime_live_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def _graphiti_base_url(taskcenter_live_auto_project_graphiti_runtime) -> str:
    port = taskcenter_live_auto_project_graphiti_runtime.stack.published_port(
        "echothink-graphiti-server-1",
        8000,
    )
    return f"http://127.0.0.1:{port}"


def _wait_for_projected_graphiti_materialization(
    taskcenter_live_auto_project_graphiti_runtime,
    *,
    entity_id: str,
    query: str,
    timeout_seconds: float = 180.0,
    require_facts: bool = True,
) -> tuple[list[dict], list[dict]]:
    base_url = _graphiti_base_url(taskcenter_live_auto_project_graphiti_runtime)
    started_at = time.time()
    deadline = time.time() + timeout_seconds
    latest_episodes: list[dict] = []
    latest_facts: list[dict] = []

    while time.time() < deadline:
        episodes_response = taskcenter_live_auto_project_graphiti_runtime.stack.request(
            "GET",
            f"{base_url}/episodes/{entity_id}?last_n=10",
        )
        search_response = taskcenter_live_auto_project_graphiti_runtime.stack.request(
            "POST",
            f"{base_url}/search",
            json_body={"query": query, "group_ids": [entity_id]},
        )
        assert episodes_response.status_code == 200
        assert search_response.status_code == 200

        latest_episodes = episodes_response.json()
        latest_facts = search_response.json()["facts"]
        episode_summaries = [
            {
                "uuid": episode.get("uuid"),
                "name": episode.get("name"),
                "source": episode.get("source"),
                "source_description": episode.get("source_description"),
                "content_preview": str(episode.get("content", ""))[:140],
            }
            for episode in latest_episodes[:3]
        ]
        fact_summaries = [
            {
                "uuid": fact.get("uuid"),
                "name": fact.get("name"),
                "fact_preview": str(fact.get("fact", ""))[:140],
            }
            for fact in latest_facts[:5]
        ]
        logger.info(
            "Polled projected Graphiti materialization entity_id=%s elapsed=%.1fs/%ss require_facts=%s episode_count=%s fact_count=%s episode_summaries=%s fact_summaries=%s",
            entity_id,
            time.time() - started_at,
            timeout_seconds,
            require_facts,
            len(latest_episodes),
            len(latest_facts),
            episode_summaries,
            fact_summaries,
        )
        if latest_episodes and (latest_facts or not require_facts):
            return latest_episodes, latest_facts
        time.sleep(3)

    raise AssertionError(
        f"Task Center did not project entity_id={entity_id} into live Graphiti within {timeout_seconds}s. "
        f"query={query!r} require_facts={require_facts} episodes={latest_episodes} facts={latest_facts}"
    )


def test_taskcenter_live_auto_project_graphiti_keeps_event_ingest_alive_when_graphiti_downstream_fails(
    taskcenter_live_auto_project_graphiti_runtime,
) -> None:
    workspace_id = str(uuid4())
    source_native_id = f"outline-doc-{uuid4().hex[:8]}"
    display_name = f"Outline Runtime Doc {uuid4().hex[:8]}"

    logger.info(
        "Posting live Task Center ingest with AUTO_PROJECT_GRAPHITI enabled workspace_id=%s source_native_id=%s",
        workspace_id,
        source_native_id,
    )
    ingest_response = taskcenter_live_auto_project_graphiti_runtime.request(
        "POST",
        "/api/v1/events/ingest",
        json_body={
            "source_component": "outline",
            "source_object_type": "document",
            "event_type": "update",
            "workspace_id": workspace_id,
            "actor_ref": "langfuse-blackbox",
            "source_native_id": source_native_id,
            "display_name": display_name,
            "deep_link": f"https://outline.local/doc/{source_native_id}",
            "payload_json": {
                "title": display_name,
                "summary": "Graphiti projection should degrade without breaking ingest.",
            },
            "observed_at": "2026-03-20T14:00:00Z",
        },
    )
    assert ingest_response.status_code == 201
    event_payload = ingest_response.json()
    event_id = event_payload["id"]
    logger.info("AUTO_PROJECT_GRAPHITI ingest created event=%s", event_payload)

    events_response = taskcenter_live_auto_project_graphiti_runtime.request(
        "GET",
        f"/api/v1/events/?workspace_id={workspace_id}&source_component=outline",
    )
    entities_response = taskcenter_live_auto_project_graphiti_runtime.request(
        "GET",
        f"/api/v1/entities/?workspace_id={workspace_id}",
    )
    event_detail_response = taskcenter_live_auto_project_graphiti_runtime.request(
        "GET",
        f"/api/v1/events/{event_id}",
    )
    assert events_response.status_code == 200
    assert entities_response.status_code == 200
    assert event_detail_response.status_code == 200

    events_payload = events_response.json()
    entities_payload = entities_response.json()
    event_detail_payload = event_detail_response.json()
    logger.info(
        "AUTO_PROJECT_GRAPHITI persisted events=%s entities=%s detail=%s",
        events_payload,
        entities_payload,
        event_detail_payload,
    )

    assert len(events_payload) == 1
    assert len(entities_payload) == 1
    assert len(event_detail_payload["entities"]) == 1

    persisted_event = event_detail_payload["event"]
    persisted_entity = entities_payload[0]
    assert persisted_event["source_component"] == "outline"
    assert persisted_event["event_type"] == "update"
    assert persisted_event["source_native_id"] == source_native_id
    assert persisted_entity["canonical_name"] == display_name
    assert persisted_entity["ontology_type"] == "document"


def test_taskcenter_live_auto_project_graphiti_projects_event_into_live_graphiti_search(
    taskcenter_live_auto_project_graphiti_runtime,
) -> None:
    workspace_id = str(uuid4())
    source_native_id = f"outline-doc-{uuid4().hex[:8]}"
    display_name = f"Project Atlas Architecture {uuid4().hex[:8]}"
    owner_name = "Alice"
    reviewer_name = "Bob"

    logger.info(
        "Posting live Task Center ingest and verifying successful Graphiti projection workspace_id=%s source_native_id=%s display_name=%s",
        workspace_id,
        source_native_id,
        display_name,
    )
    ingest_response = taskcenter_live_auto_project_graphiti_runtime.request(
        "POST",
        "/api/v1/events/ingest",
        json_body={
            "source_component": "outline",
            "source_object_type": "document",
            "event_type": "update",
            "workspace_id": workspace_id,
            "actor_ref": "platform-user",
            "source_native_id": source_native_id,
            "display_name": display_name,
            "deep_link": f"https://outline.local/doc/{source_native_id}",
            "payload_json": {
                "title": display_name,
                "summary": (
                    f"{owner_name} owns the Project Atlas architecture document and "
                    f"{reviewer_name} reviews it before publication."
                ),
                "owner": owner_name,
                "reviewer": reviewer_name,
            },
            # Keep the projected episode in the past so Graphiti's episode
            # retrieval path includes it at the server's current reference_time.
            "observed_at": "2026-03-20T10:00:00Z",
        },
    )
    assert ingest_response.status_code == 201
    event_id = ingest_response.json()["id"]

    event_detail_response = taskcenter_live_auto_project_graphiti_runtime.request(
        "GET",
        f"/api/v1/events/{event_id}",
    )
    assert event_detail_response.status_code == 200
    event_detail_payload = event_detail_response.json()
    entity_id = event_detail_payload["entities"][0]["entity"]["id"]
    logger.info(
        "Task Center persisted event_id=%s entity_id=%s detail=%s",
        event_id,
        entity_id,
        event_detail_payload,
    )

    episodes, facts = _wait_for_projected_graphiti_materialization(
        taskcenter_live_auto_project_graphiti_runtime,
        entity_id=entity_id,
        query="Project Atlas architecture owner reviewer",
    )
    episode_text = " ".join(str(item.get("content", "")) for item in episodes)
    fact_text = " ".join(
        str(value)
        for fact in facts
        for value in (fact.get("name", ""), fact.get("fact", ""))
    )
    logger.info(
        "Live Graphiti projection materialized entity_id=%s episodes=%s facts=%s",
        entity_id,
        episodes,
        facts,
    )

    assert display_name in episode_text
    assert owner_name in episode_text
    assert owner_name in fact_text or reviewer_name in fact_text or "Atlas" in fact_text

    delete_response = taskcenter_live_auto_project_graphiti_runtime.stack.request(
        "DELETE",
        f"{_graphiti_base_url(taskcenter_live_auto_project_graphiti_runtime)}/group/{entity_id}",
    )
    assert delete_response.status_code == 200
