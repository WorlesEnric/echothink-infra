import logging
import time
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.graphiti_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra, pytest.mark.infra_focus]


def _graphiti_base_url(blackbox_stack) -> str:
    port = blackbox_stack.published_port("echothink-graphiti-server-1", 8000)
    return f"http://127.0.0.1:{port}"


def _wait_for_episode_and_facts(
    blackbox_stack,
    *,
    base_url: str,
    group_id: str,
    query: str,
    timeout_seconds: float = 90.0,
) -> tuple[list[dict], list[dict]]:
    deadline = time.time() + timeout_seconds
    last_episodes: list[dict] = []
    last_facts: list[dict] = []

    while time.time() < deadline:
        episodes_response = blackbox_stack.request(
            "GET",
            f"{base_url}/episodes/{group_id}?last_n=10",
        )
        search_response = blackbox_stack.request(
            "POST",
            f"{base_url}/search",
            json_body={"query": query, "group_ids": [group_id]},
        )
        assert episodes_response.status_code == 200
        assert search_response.status_code == 200

        last_episodes = episodes_response.json()
        last_facts = search_response.json()["facts"]
        if last_episodes and last_facts:
            return last_episodes, last_facts
        time.sleep(3)

    raise AssertionError(
        f"Timed out waiting for Graphiti ingestion group_id={group_id} "
        f"episodes={last_episodes} facts={last_facts}"
    )


def _wait_for_multi_message_materialization(
    blackbox_stack,
    *,
    base_url: str,
    group_id: str,
    query: str,
    required_episode_texts: list[str],
    timeout_seconds: float = 120.0,
) -> tuple[list[dict], list[dict]]:
    deadline = time.time() + timeout_seconds
    latest_episodes: list[dict] = []
    latest_facts: list[dict] = []

    while time.time() < deadline:
        episodes_response = blackbox_stack.request(
            "GET",
            f"{base_url}/episodes/{group_id}?last_n=10",
        )
        search_response = blackbox_stack.request(
            "POST",
            f"{base_url}/search",
            json_body={"query": query, "group_ids": [group_id]},
        )
        assert episodes_response.status_code == 200
        assert search_response.status_code == 200

        latest_episodes = episodes_response.json()
        latest_facts = search_response.json()["facts"]
        combined_episode_text = " ".join(episode.get("content", "") for episode in latest_episodes)
        combined_fact_text = " ".join(
            str(value)
            for fact in latest_facts
            for value in (fact.get("name", ""), fact.get("fact", ""))
        )
        episode_ready = all(text in combined_episode_text for text in required_episode_texts)
        fact_ready = (
            len(latest_facts) >= 2
            or (
                ("Alice" in combined_fact_text or "OWNS" in combined_fact_text)
                and ("Bob" in combined_fact_text or "REVIEWS" in combined_fact_text)
            )
        )
        logger.info(
            "Polling Graphiti multi-message group_id=%s episode_count=%s fact_count=%s episode_ready=%s fact_ready=%s",
            group_id,
            len(latest_episodes),
            len(latest_facts),
            episode_ready,
            fact_ready,
        )
        if episode_ready and fact_ready:
            return latest_episodes, latest_facts
        time.sleep(3)

    raise AssertionError(
        f"Timed out waiting for Graphiti multi-message materialization group_id={group_id} "
        f"episodes={latest_episodes} facts={latest_facts}"
    )


def _wait_for_group_cleanup(
    blackbox_stack,
    *,
    base_url: str,
    group_id: str,
    query: str,
    timeout_seconds: float = 60.0,
) -> None:
    deadline = time.time() + timeout_seconds
    latest_episodes: list[dict] = []
    latest_facts: list[dict] = []

    while time.time() < deadline:
        episodes_response = blackbox_stack.request(
            "GET",
            f"{base_url}/episodes/{group_id}?last_n=10",
        )
        search_response = blackbox_stack.request(
            "POST",
            f"{base_url}/search",
            json_body={"query": query, "group_ids": [group_id]},
        )
        assert episodes_response.status_code == 200
        assert search_response.status_code == 200
        latest_episodes = episodes_response.json()
        latest_facts = search_response.json()["facts"]
        logger.info(
            "Polling Graphiti cleanup group_id=%s episode_count=%s fact_count=%s",
            group_id,
            len(latest_episodes),
            len(latest_facts),
        )
        if latest_episodes == [] and latest_facts == []:
            return
        time.sleep(2)

    raise AssertionError(
        f"Timed out waiting for Graphiti cleanup group_id={group_id} "
        f"episodes={latest_episodes} facts={latest_facts}"
    )


def test_graphiti_health_openapi_and_message_queue_are_available(blackbox_stack) -> None:
    base_url = _graphiti_base_url(blackbox_stack)
    group_id = f"graphiti-blackbox-{uuid4().hex[:8]}"
    logger.info("Checking Graphiti health/openapi and queueing a message batch group_id=%s", group_id)

    health_response = blackbox_stack.request("GET", f"{base_url}/healthcheck")
    openapi_response = blackbox_stack.request("GET", f"{base_url}/openapi.json")
    messages_response = blackbox_stack.request(
        "POST",
        f"{base_url}/messages",
        json_body={
            "group_id": group_id,
            "messages": [
                {
                    "content": "Update the outline title to match the latest architecture notes.",
                    "uuid": f"msg-{uuid4()}",
                    "name": "user",
                    "role_type": "user",
                    "role": "tester",
                    "timestamp": "2026-03-18T10:00:00Z",
                    "source_description": "blackbox smoke test",
                }
            ],
        },
    )
    openapi_payload = openapi_response.json()
    messages_payload = messages_response.json()
    logger.info(
        "Graphiti endpoints available=%s queued_message_success=%s",
        sorted(openapi_payload["paths"].keys())[:6],
        messages_payload["success"],
    )

    assert health_response.status_code == 200
    assert "/search" in openapi_payload["paths"]
    assert messages_response.status_code == 202
    assert messages_payload["success"] is True


def test_graphiti_message_ingest_and_search_query_succeed_with_the_configured_embedding_provider(
    blackbox_stack,
) -> None:
    base_url = _graphiti_base_url(blackbox_stack)
    group_id = f"search-blackbox-{uuid4().hex[:8]}"
    message_text = "Alice updates Outline architecture notes for Project Atlas."
    logger.info("Submitting Graphiti message batch and then issuing a live search query group_id=%s", group_id)

    messages_response = blackbox_stack.request(
        "POST",
        f"{base_url}/messages",
        json_body={
            "group_id": group_id,
            "messages": [
                {
                    "content": message_text,
                    "uuid": f"msg-{uuid4()}",
                    "name": "user",
                    "role_type": "user",
                    "role": "tester",
                    "timestamp": "2026-03-20T10:00:00Z",
                    "source_description": "graphiti live search test",
                }
            ],
        },
    )
    assert messages_response.status_code == 202

    episodes, facts = _wait_for_episode_and_facts(
        blackbox_stack,
        base_url=base_url,
        group_id=group_id,
        query="Project Atlas architecture notes",
    )
    logger.info(
        "Graphiti ingested episodes=%s facts=%s for group_id=%s",
        episodes,
        facts,
        group_id,
    )

    assert len(episodes) >= 1
    assert message_text in episodes[0]["content"]
    assert len(facts) >= 1
    fact_text = " ".join(
        str(value)
        for fact in facts
        for value in (
            fact.get("name", ""),
            fact.get("fact", ""),
        )
    )
    assert "Atlas" in fact_text or "Outline" in fact_text


def test_graphiti_accumulates_multiple_messages_for_one_group_and_group_delete_cleans_everything(
    blackbox_stack,
) -> None:
    base_url = _graphiti_base_url(blackbox_stack)
    group_id = f"multi-blackbox-{uuid4().hex[:8]}"
    message_one = "Alice owns the Project Atlas architecture document."
    message_two = "Bob reviews the Project Atlas architecture document before release."
    logger.info(
        "Submitting two Graphiti message batches into the same group and then deleting the group group_id=%s",
        group_id,
    )

    for timestamp, content in (
        # Keep these safely in the past because Graphiti episode retrieval is
        # evaluated relative to the server's current reference_time.
        ("2026-03-20T09:00:00Z", message_one),
        ("2026-03-20T09:05:00Z", message_two),
    ):
        response = blackbox_stack.request(
            "POST",
            f"{base_url}/messages",
            json_body={
                "group_id": group_id,
                "messages": [
                    {
                        "content": content,
                        "uuid": f"msg-{uuid4()}",
                        "name": "user",
                        "role_type": "user",
                        "role": "tester",
                        "timestamp": timestamp,
                        "source_description": "graphiti multi-message regression test",
                    }
                ],
            },
        )
        assert response.status_code == 202

    episodes, facts = _wait_for_multi_message_materialization(
        blackbox_stack,
        base_url=base_url,
        group_id=group_id,
        query="Project Atlas architecture ownership review",
        required_episode_texts=[message_one, message_two],
    )
    logger.info(
        "Graphiti multi-message materialized group_id=%s episodes=%s facts=%s",
        group_id,
        episodes,
        facts,
    )

    assert len(episodes) >= 2
    combined_episode_text = " ".join(episode.get("content", "") for episode in episodes)
    assert "Alice owns the Project Atlas architecture document." in combined_episode_text
    assert "Bob reviews the Project Atlas architecture document before release." in combined_episode_text

    combined_fact_text = " ".join(
        str(value)
        for fact in facts
        for value in (fact.get("name", ""), fact.get("fact", ""))
    )
    assert "Atlas" in combined_fact_text or "Alice" in combined_fact_text or "Bob" in combined_fact_text

    delete_response = blackbox_stack.request(
        "DELETE",
        f"{base_url}/group/{group_id}",
    )
    assert delete_response.status_code == 200
    assert delete_response.json()["success"] is True

    _wait_for_group_cleanup(
        blackbox_stack,
        base_url=base_url,
        group_id=group_id,
        query="Project Atlas architecture ownership review",
    )


def test_graphiti_search_respects_group_isolation_between_independent_conversations(blackbox_stack) -> None:
    base_url = _graphiti_base_url(blackbox_stack)
    atlas_group = f"isolation-atlas-{uuid4().hex[:8]}"
    borealis_group = f"isolation-borealis-{uuid4().hex[:8]}"
    atlas_message = "Project Atlas stores Outline snapshots in MinIO for recovery."
    borealis_message = "Project Borealis dispatches Hatchet workflows for approvals."
    logger.info(
        "Submitting two independent Graphiti groups and verifying search results stay scoped atlas_group=%s borealis_group=%s",
        atlas_group,
        borealis_group,
    )

    try:
        for group_id, timestamp, content in (
            (atlas_group, "2026-03-20T08:00:00Z", atlas_message),
            (borealis_group, "2026-03-20T08:05:00Z", borealis_message),
        ):
            response = blackbox_stack.request(
                "POST",
                f"{base_url}/messages",
                json_body={
                    "group_id": group_id,
                    "messages": [
                        {
                            "content": content,
                            "uuid": f"msg-{uuid4()}",
                            "name": "user",
                            "role_type": "user",
                            "role": "tester",
                            "timestamp": timestamp,
                            "source_description": "graphiti group isolation test",
                        }
                    ],
                },
            )
            assert response.status_code == 202

        atlas_episodes, atlas_facts = _wait_for_episode_and_facts(
            blackbox_stack,
            base_url=base_url,
            group_id=atlas_group,
            query="Project Atlas MinIO Outline",
        )
        borealis_episodes, borealis_facts = _wait_for_episode_and_facts(
            blackbox_stack,
            base_url=base_url,
            group_id=borealis_group,
            query="Project Borealis Hatchet approvals",
        )
        logger.info(
            "Graphiti isolation materialized atlas_episodes=%s atlas_facts=%s borealis_episodes=%s borealis_facts=%s",
            atlas_episodes,
            atlas_facts,
            borealis_episodes,
            borealis_facts,
        )

        assert any(atlas_message in episode.get("content", "") for episode in atlas_episodes)
        assert any(borealis_message in episode.get("content", "") for episode in borealis_episodes)

        atlas_cross_search = blackbox_stack.request(
            "POST",
            f"{base_url}/search",
            json_body={"query": "Project Borealis Hatchet approvals", "group_ids": [atlas_group]},
        )
        borealis_cross_search = blackbox_stack.request(
            "POST",
            f"{base_url}/search",
            json_body={"query": "Project Atlas MinIO Outline", "group_ids": [borealis_group]},
        )
        assert atlas_cross_search.status_code == 200
        assert borealis_cross_search.status_code == 200
        logger.info(
            "Graphiti cross-group search atlas_group_payload=%s borealis_group_payload=%s",
            atlas_cross_search.json(),
            borealis_cross_search.json(),
        )

        atlas_cross_serialized = str(atlas_cross_search.json())
        borealis_cross_serialized = str(borealis_cross_search.json())
        assert "Atlas" in atlas_cross_serialized or "MinIO" in atlas_cross_serialized
        assert "Borealis" not in atlas_cross_serialized
        assert "Hatchet" not in atlas_cross_serialized

        assert "Borealis" in borealis_cross_serialized or "Hatchet" in borealis_cross_serialized
        assert "Atlas" not in borealis_cross_serialized
        assert "MinIO" not in borealis_cross_serialized
    finally:
        for group_id, query in (
            (atlas_group, "Project Atlas MinIO Outline"),
            (borealis_group, "Project Borealis Hatchet approvals"),
        ):
            delete_response = blackbox_stack.request("DELETE", f"{base_url}/group/{group_id}")
            if delete_response.status_code == 200:
                _wait_for_group_cleanup(
                    blackbox_stack,
                    base_url=base_url,
                    group_id=group_id,
                    query=query,
                )


def test_graphiti_multi_turn_multi_entity_search_remains_stable_across_repeated_queries(
    blackbox_stack,
) -> None:
    base_url = _graphiti_base_url(blackbox_stack)
    group_id = f"stability-blackbox-{uuid4().hex[:8]}"
    messages = [
        "Alice owns the Atlas architecture notes and keeps the source of truth updated.",
        "Bob reviews Atlas before release while Carol stores Atlas snapshots in MinIO.",
        "Atlas now authenticates through Supabase and records operational facts for search.",
    ]

    logger.info(
        "Submitting Graphiti multi-turn stability probe group_id=%s messages=%s",
        group_id,
        messages,
    )

    try:
        for index, content in enumerate(messages):
            response = blackbox_stack.request(
                "POST",
                f"{base_url}/messages",
                json_body={
                    "group_id": group_id,
                    "messages": [
                        {
                            "content": content,
                            "uuid": f"msg-{uuid4()}",
                            "name": "user",
                            "role_type": "user",
                            "role": "tester",
                            "timestamp": f"2026-03-20T10:0{index}:00Z",
                            "source_description": "graphiti multi-turn stability regression",
                        }
                    ],
                },
            )
            assert response.status_code == 202

        episodes, first_facts = _wait_for_multi_message_materialization(
            blackbox_stack,
            base_url=base_url,
            group_id=group_id,
            query="Atlas Alice Bob Carol MinIO Supabase",
            required_episode_texts=messages,
        )
        second_search_response = blackbox_stack.request(
            "POST",
            f"{base_url}/search",
            json_body={"query": "Atlas Alice Bob Carol MinIO Supabase", "group_ids": [group_id]},
        )
        assert second_search_response.status_code == 200
        second_facts = second_search_response.json()["facts"]

        combined_episode_text = " ".join(episode.get("content", "") for episode in episodes)
        first_fact_text = " ".join(
            str(value)
            for fact in first_facts
            for value in (fact.get("name", ""), fact.get("fact", ""))
        )
        second_fact_text = " ".join(
            str(value)
            for fact in second_facts
            for value in (fact.get("name", ""), fact.get("fact", ""))
        )
        logger.info(
            "Graphiti repeated search stability group_id=%s episodes=%s first_facts=%s second_facts=%s",
            group_id,
            episodes,
            first_facts,
            second_facts,
        )

        assert len(episodes) >= 3
        for message in messages:
            assert message in combined_episode_text

        for serialized in (first_fact_text, second_fact_text):
            assert "Atlas" in serialized
            assert any(marker in serialized for marker in ("Alice", "Bob", "Carol", "MinIO", "Supabase"))
    finally:
        delete_response = blackbox_stack.request("DELETE", f"{base_url}/group/{group_id}")
        if delete_response.status_code == 200:
            _wait_for_group_cleanup(
                blackbox_stack,
                base_url=base_url,
                group_id=group_id,
                query="Atlas Alice Bob Carol MinIO Supabase",
            )
