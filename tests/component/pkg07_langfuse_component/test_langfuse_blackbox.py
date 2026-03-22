import logging
import time
from urllib.parse import urlencode
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.langfuse_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def _wait_for_trace_materialization(
    langfuse_live_context,
    *,
    trace_id: str,
    expected_observations: int,
    timeout_seconds: float = 30.0,
) -> tuple[dict, dict]:
    deadline = time.time() + timeout_seconds
    latest_detail: dict = {}
    latest_observations: dict = {}

    while time.time() < deadline:
        detail_response = langfuse_live_context.public_request("GET", f"/api/public/traces/{trace_id}")
        observations_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/observations?traceId={trace_id}&limit=10",
        )

        if detail_response.status_code == 200 and observations_response.status_code == 200:
            latest_detail = detail_response.json()
            latest_observations = observations_response.json()
            observation_count = len(latest_observations.get("data", []))
            logger.info(
                "Polled Langfuse trace trace_id=%s observation_count=%s detail_observations=%s",
                trace_id,
                observation_count,
                len(latest_detail.get("observations", [])),
            )
            if (
                observation_count >= expected_observations
                and len(latest_detail.get("observations", [])) >= expected_observations
            ):
                return latest_detail, latest_observations

        time.sleep(1)

    raise AssertionError(
        f"Langfuse trace {trace_id} did not materialize {expected_observations} observations; "
        f"detail={latest_detail} observations={latest_observations}"
    )


def _wait_for_score_materialization(
    langfuse_live_context,
    *,
    score_id: str,
    timeout_seconds: float = 30.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_scores_payload: dict = {}

    while time.time() < deadline:
        scores_response = langfuse_live_context.public_request(
            "GET",
            "/api/public/scores",
        )
        if scores_response.status_code == 200:
            latest_scores_payload = scores_response.json()
            latest_ids = [item.get("id") for item in latest_scores_payload.get("data", [])]
            logger.info(
                "Polled Langfuse scores score_id=%s visible_count=%s ids=%s",
                score_id,
                len(latest_ids),
                latest_ids[:10],
            )
            matching = next(
                (item for item in latest_scores_payload.get("data", []) if item.get("id") == score_id),
                None,
            )
            if matching is not None:
                return matching
        time.sleep(1)

    raise AssertionError(
        f"Langfuse score {score_id} never appeared in /api/public/scores; latest={latest_scores_payload}"
    )


def _wait_for_dataset_run_materialization(
    langfuse_live_context,
    *,
    dataset_name: str,
    run_name: str,
    expected_item_count: int,
    timeout_seconds: float = 30.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}

    while time.time() < deadline:
        run_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/datasets/{dataset_name}/runs/{run_name}",
        )
        if run_response.status_code == 200:
            latest_payload = run_response.json()
            item_count = len(latest_payload.get("datasetRunItems", []))
            logger.info(
                "Polled Langfuse dataset run dataset_name=%s run_name=%s item_count=%s payload=%s",
                dataset_name,
                run_name,
                item_count,
                latest_payload,
            )
            if item_count >= expected_item_count:
                return latest_payload
        time.sleep(1)

    raise AssertionError(
        f"Langfuse dataset run dataset_name={dataset_name} run_name={run_name} "
        f"did not materialize {expected_item_count} items; latest={latest_payload}"
    )


def test_langfuse_public_health_and_bootstrap_pages_are_reachable(blackbox_stack) -> None:
    logger.info("Checking Langfuse health plus the setup/sign-in bootstrap pages")

    health_response = blackbox_stack.request("GET", "http://127.0.0.1:3100/api/public/health")
    setup_response = blackbox_stack.request("GET", "http://127.0.0.1:3100/setup")
    signin_response = blackbox_stack.request("GET", "http://127.0.0.1:3100/auth/sign-in")
    health_payload = health_response.json()
    logger.info(
        "Langfuse status=%s version=%s setup_html=%s signin_html=%s",
        health_payload["status"],
        health_payload["version"],
        len(setup_response.text),
        len(signin_response.text),
    )

    assert health_response.status_code == 200
    assert health_payload["status"] == "OK"
    assert "Langfuse" in setup_response.text
    assert "Langfuse" in signin_response.text


def test_langfuse_project_api_requires_an_authenticated_session(blackbox_stack) -> None:
    logger.info("Verifying that Langfuse still requires a signed-in session before project APIs are usable")

    session_response = blackbox_stack.request("GET", "http://127.0.0.1:3100/api/auth/session")
    projects_response = blackbox_stack.request("GET", "http://127.0.0.1:3100/api/public/projects")
    logger.info(
        "Langfuse session_payload=%s projects_status=%s",
        session_response.text.strip(),
        projects_response.status_code,
    )

    assert session_response.status_code == 200
    assert session_response.json() == {}
    assert projects_response.status_code == 401
    assert "No authorization header" in projects_response.text


def test_langfuse_live_signup_onboarding_ingests_trace_span_generation_and_reads_them_back(
    langfuse_live_context,
) -> None:
    trace_id = f"trace-{uuid4().hex[:12]}"
    span_id = f"span-{uuid4().hex[:12]}"
    generation_id = f"generation-{uuid4().hex[:12]}"
    session_id = f"session-{uuid4().hex[:10]}"
    trace_name = f"langfuse-blackbox-{uuid4().hex[:8]}"
    timestamp = "2026-03-20T13:00:00Z"
    completion_timestamp = "2026-03-20T13:00:02Z"
    end_timestamp = "2026-03-20T13:00:03Z"

    logger.info(
        "Using live Langfuse account email=%s organization_id=%s project_id=%s public_key=%s",
        langfuse_live_context.email,
        langfuse_live_context.organization_id,
        langfuse_live_context.project_id,
        langfuse_live_context.public_key,
    )

    ingestion_response = langfuse_live_context.public_request(
        "POST",
        "/api/public/ingestion",
        headers={"Content-Type": "application/json"},
        json_body={
            "batch": [
                {
                    "id": str(uuid4()),
                    "timestamp": timestamp,
                    "type": "trace-create",
                    "body": {
                        "id": trace_id,
                        "timestamp": timestamp,
                        "environment": "blackbox",
                        "name": trace_name,
                        "userId": "langfuse-blackbox-user",
                        "input": {"task": "observe-doc-update"},
                        "output": {"status": "queued"},
                        "sessionId": session_id,
                        "release": "test-suite",
                        "version": "p1",
                        "metadata": {"suite": "pytest", "component": "langfuse"},
                        "tags": ["blackbox", "p1", "langfuse"],
                        "public": False,
                    },
                },
                {
                    "id": str(uuid4()),
                    "timestamp": timestamp,
                    "type": "span-create",
                    "body": {
                        "id": span_id,
                        "traceId": trace_id,
                        "name": "prepare-outline-update",
                        "startTime": timestamp,
                        "endTime": end_timestamp,
                        "input": {"document": "architecture-notes"},
                        "output": {"status": "prepared"},
                        "metadata": {"phase": "prepare"},
                        "environment": "blackbox",
                    },
                },
                {
                    "id": str(uuid4()),
                    "timestamp": timestamp,
                    "type": "generation-create",
                    "body": {
                        "id": generation_id,
                        "traceId": trace_id,
                        "parentObservationId": span_id,
                        "name": "draft-outline-patch",
                        "startTime": timestamp,
                        "completionStartTime": completion_timestamp,
                        "endTime": end_timestamp,
                        "model": "gpt-4o-mini",
                        "modelParameters": {"temperature": 0},
                        "input": [{"role": "user", "content": "Summarize the change set."}],
                        "output": "Updated summary and acceptance notes.",
                        "usage": {"promptTokens": 12, "completionTokens": 4, "totalTokens": 16},
                        "metadata": {"phase": "generation"},
                        "environment": "blackbox",
                    },
                },
            ],
            "metadata": {"test": "langfuse_live_blackbox"},
        },
        timeout_seconds=60.0,
    )
    ingestion_payload = ingestion_response.json()
    logger.info("Langfuse ingestion response status=%s payload=%s", ingestion_response.status_code, ingestion_payload)

    assert ingestion_response.status_code in {200, 207}
    assert ingestion_payload["errors"] == []
    assert len(ingestion_payload["successes"]) == 3

    trace_detail_payload, observations_payload = _wait_for_trace_materialization(
        langfuse_live_context,
        trace_id=trace_id,
        expected_observations=2,
    )

    traces_response = langfuse_live_context.public_request(
        "GET",
        f"/api/public/traces?name={trace_name}&limit=10",
    )
    generation_response = langfuse_live_context.public_request(
        "GET",
        f"/api/public/observations/{generation_id}",
    )
    span_response = langfuse_live_context.public_request(
        "GET",
        f"/api/public/observations/{span_id}",
    )
    assert traces_response.status_code == 200
    assert generation_response.status_code == 200
    assert span_response.status_code == 200

    traces_payload = traces_response.json()
    generation_payload = generation_response.json()
    span_payload = span_response.json()
    logger.info(
        "Langfuse trace list=%s detail=%s observations=%s generation=%s span=%s",
        traces_payload,
        trace_detail_payload,
        observations_payload,
        generation_payload,
        span_payload,
    )

    assert traces_payload["data"][0]["id"] == trace_id
    assert traces_payload["data"][0]["name"] == trace_name

    assert trace_detail_payload["id"] == trace_id
    assert trace_detail_payload["name"] == trace_name
    assert trace_detail_payload["sessionId"] == session_id
    assert trace_detail_payload["environment"] == "blackbox"
    assert len(trace_detail_payload["observations"]) == 2
    assert {item["id"] for item in trace_detail_payload["observations"]} == {span_id, generation_id}
    assert {item["type"] for item in trace_detail_payload["observations"]} == {"SPAN", "GENERATION"}

    assert len(observations_payload["data"]) == 2
    assert {item["id"] for item in observations_payload["data"]} == {span_id, generation_id}

    assert span_payload["id"] == span_id
    assert span_payload["traceId"] == trace_id
    assert span_payload["type"] == "SPAN"
    assert span_payload["name"] == "prepare-outline-update"
    assert span_payload["output"]["status"] == "prepared"

    assert generation_payload["id"] == generation_id
    assert generation_payload["traceId"] == trace_id
    assert generation_payload["parentObservationId"] == span_id
    assert generation_payload["type"] == "GENERATION"
    assert generation_payload["model"] == "gpt-4o-mini"
    assert generation_payload["usage"]["total"] == 16
    assert generation_payload["usageDetails"]["total"] == 16
    assert generation_payload["output"] == "Updated summary and acceptance notes."

    delete_response = langfuse_live_context.public_request(
        "DELETE",
        f"/api/public/traces/{trace_id}",
    )
    assert delete_response.status_code == 200
    delete_payload = delete_response.json()
    logger.info("Deleted Langfuse trace trace_id=%s payload=%s", trace_id, delete_payload)
    assert delete_payload["message"] == "Trace deleted successfully"

    deleted_trace_response = langfuse_live_context.public_request(
        "GET",
        f"/api/public/traces/{trace_id}",
    )
    logger.info(
        "Langfuse delete follow-up trace_id=%s status=%s payload=%s",
        trace_id,
        deleted_trace_response.status_code,
        deleted_trace_response.text[:800],
    )
    assert deleted_trace_response.status_code in {200, 404}
    if deleted_trace_response.status_code == 200:
        deleted_trace_payload = deleted_trace_response.json()
        assert deleted_trace_payload["id"] == trace_id


def test_langfuse_public_scores_can_be_created_and_listed_for_a_live_trace(
    langfuse_live_context,
) -> None:
    trace_id = f"trace-{uuid4().hex[:12]}"
    span_id = f"span-{uuid4().hex[:12]}"
    trace_name = f"langfuse-score-blackbox-{uuid4().hex[:8]}"
    score_name = f"bbx-score-{uuid4().hex[:8]}"
    timestamp = "2026-03-20T15:00:00Z"
    end_timestamp = "2026-03-20T15:00:02Z"

    logger.info(
        "Creating Langfuse trace for score coverage trace_id=%s span_id=%s score_name=%s",
        trace_id,
        span_id,
        score_name,
    )
    ingestion_response = langfuse_live_context.public_request(
        "POST",
        "/api/public/ingestion",
        headers={"Content-Type": "application/json"},
        json_body={
            "batch": [
                {
                    "id": str(uuid4()),
                    "timestamp": timestamp,
                    "type": "trace-create",
                    "body": {
                        "id": trace_id,
                        "timestamp": timestamp,
                        "environment": "blackbox",
                        "name": trace_name,
                        "input": {"task": "score-live-trace"},
                        "output": {"status": "prepared"},
                    },
                },
                {
                    "id": str(uuid4()),
                    "timestamp": timestamp,
                    "type": "span-create",
                    "body": {
                        "id": span_id,
                        "traceId": trace_id,
                        "name": "scoreable-operation",
                        "startTime": timestamp,
                        "endTime": end_timestamp,
                        "input": {"phase": "prepare"},
                        "output": {"phase": "done"},
                        "environment": "blackbox",
                    },
                },
            ]
        },
        timeout_seconds=60.0,
    )
    ingestion_payload = ingestion_response.json()
    logger.info(
        "Langfuse score setup ingestion status=%s payload=%s",
        ingestion_response.status_code,
        ingestion_payload,
    )
    assert ingestion_response.status_code in {200, 207}
    assert ingestion_payload["errors"] == []

    _wait_for_trace_materialization(
        langfuse_live_context,
        trace_id=trace_id,
        expected_observations=1,
    )

    create_score_response = langfuse_live_context.public_request(
        "POST",
        "/api/public/scores",
        headers={"Content-Type": "application/json"},
        json_body={
            "name": score_name,
            "value": 0.91,
            "traceId": trace_id,
            "observationId": span_id,
        },
    )
    assert create_score_response.status_code == 200
    created_score_payload = create_score_response.json()
    logger.info(
        "Created Langfuse score status=%s payload=%s",
        create_score_response.status_code,
        created_score_payload,
    )
    created_score_id = created_score_payload["id"]

    listed_score_payload = _wait_for_score_materialization(
        langfuse_live_context,
        score_id=created_score_id,
    )
    logger.info(
        "Materialized Langfuse score score_id=%s payload=%s",
        created_score_id,
        listed_score_payload,
    )

    assert listed_score_payload["id"] == created_score_id
    assert listed_score_payload["name"] == score_name
    assert listed_score_payload["traceId"] == trace_id
    assert listed_score_payload["observationId"] == span_id

    delete_response = langfuse_live_context.public_request(
        "DELETE",
        f"/api/public/traces/{trace_id}",
    )
    assert delete_response.status_code == 200


def test_langfuse_public_datasets_dataset_items_and_prompts_live_roundtrip(
    langfuse_live_context,
) -> None:
    dataset_name = f"bbx-dataset-{uuid4().hex[:10]}"
    prompt_name = f"bbx-prompt-{uuid4().hex[:10]}"
    dataset_item_id: str | None = None
    prompt_created = False

    logger.info(
        "Creating Langfuse dataset and prompt dataset_name=%s prompt_name=%s project_id=%s",
        dataset_name,
        prompt_name,
        langfuse_live_context.project_id,
    )

    try:
        create_dataset_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/v2/datasets",
            headers={"Content-Type": "application/json"},
            json_body={
                "name": dataset_name,
                "description": "Live blackbox dataset coverage",
                "metadata": {"suite": "pytest", "component": "langfuse"},
            },
        )
        assert create_dataset_response.status_code == 200
        created_dataset_payload = create_dataset_response.json()
        logger.info(
            "Created Langfuse dataset status=%s payload=%s",
            create_dataset_response.status_code,
            created_dataset_payload,
        )
        assert created_dataset_payload["name"] == dataset_name
        assert created_dataset_payload["description"] == "Live blackbox dataset coverage"

        create_item_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/dataset-items",
            headers={"Content-Type": "application/json"},
            json_body={
                "datasetName": dataset_name,
                "input": {"question": "What changed in the runtime pipeline?"},
                "expectedOutput": {"answer": "The schedule was re-armed."},
                "metadata": {"source": "blackbox"},
            },
        )
        assert create_item_response.status_code == 200
        created_item_payload = create_item_response.json()
        dataset_item_id = created_item_payload["id"]
        logger.info(
            "Created Langfuse dataset item status=%s payload=%s",
            create_item_response.status_code,
            created_item_payload,
        )
        assert created_item_payload["datasetName"] == dataset_name
        assert created_item_payload["input"]["question"] == "What changed in the runtime pipeline?"

        list_datasets_response = langfuse_live_context.public_request(
            "GET",
            "/api/public/v2/datasets?limit=100",
        )
        get_dataset_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/v2/datasets/{dataset_name}",
        )
        list_items_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/dataset-items?datasetName={dataset_name}&limit=20",
        )
        get_item_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/dataset-items/{dataset_item_id}",
        )
        assert list_datasets_response.status_code == 200
        assert get_dataset_response.status_code == 200
        assert list_items_response.status_code == 200
        assert get_item_response.status_code == 200

        listed_datasets_payload = list_datasets_response.json()
        listed_items_payload = list_items_response.json()
        logger.info(
            "Langfuse dataset listing datasets=%s items=%s dataset_detail=%s item_detail=%s",
            listed_datasets_payload,
            listed_items_payload,
            get_dataset_response.json(),
            get_item_response.json(),
        )

        assert any(item["name"] == dataset_name for item in listed_datasets_payload["data"])
        assert get_dataset_response.json()["id"] == created_dataset_payload["id"]
        assert listed_items_payload["data"][0]["id"] == dataset_item_id
        assert get_item_response.json()["id"] == dataset_item_id

        create_prompt_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/v2/prompts",
            headers={"Content-Type": "application/json"},
            json_body={
                "name": prompt_name,
                "prompt": "Summarize {{document}} in one sentence.",
                "labels": ["production"],
                "tags": ["blackbox", "pytest"],
                "commitMessage": "Create live blackbox prompt",
            },
        )
        assert create_prompt_response.status_code in {200, 201}
        created_prompt_payload = create_prompt_response.json()
        prompt_created = True
        logger.info(
            "Created Langfuse prompt status=%s payload=%s",
            create_prompt_response.status_code,
            created_prompt_payload,
        )
        assert created_prompt_payload["name"] == prompt_name
        assert created_prompt_payload["type"] == "text"
        assert "production" in created_prompt_payload["labels"]
        assert "latest" in created_prompt_payload["labels"]

        list_prompts_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/v2/prompts?name={prompt_name}",
        )
        get_prompt_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/v2/prompts/{prompt_name}?label=production",
        )
        assert list_prompts_response.status_code == 200
        assert get_prompt_response.status_code == 200
        listed_prompts_payload = list_prompts_response.json()
        fetched_prompt_payload = get_prompt_response.json()
        logger.info(
            "Langfuse prompt listing=%s fetched=%s",
            listed_prompts_payload,
            fetched_prompt_payload,
        )

        assert listed_prompts_payload["data"][0]["name"] == prompt_name
        assert fetched_prompt_payload["name"] == prompt_name
        assert fetched_prompt_payload["version"] == 1
        assert fetched_prompt_payload["prompt"] == "Summarize {{document}} in one sentence."
    finally:
        if dataset_item_id is not None:
            delete_item_response = langfuse_live_context.public_request(
                "DELETE",
                f"/api/public/dataset-items/{dataset_item_id}",
            )
            assert delete_item_response.status_code == 200
        if prompt_created:
            delete_prompt_response = langfuse_live_context.public_request(
                "DELETE",
                f"/api/public/v2/prompts/{prompt_name}",
            )
            assert delete_prompt_response.status_code == 204


def test_langfuse_public_score_configs_and_annotation_queues_live_roundtrip(
    langfuse_live_context,
) -> None:
    trace_id = f"trace-{uuid4().hex[:12]}"
    score_config_name = f"bbx-score-config-{uuid4().hex[:8]}"
    queue_name = f"bbx-annotation-queue-{uuid4().hex[:8]}"
    timestamp = "2026-03-21T03:10:00Z"
    score_config_id: str | None = None
    queue_id: str | None = None
    queue_item_id: str | None = None

    logger.info(
        "Creating Langfuse score config and annotation queue trace_id=%s score_config_name=%s queue_name=%s",
        trace_id,
        score_config_name,
        queue_name,
    )

    ingestion_response = langfuse_live_context.public_request(
        "POST",
        "/api/public/ingestion",
        headers={"Content-Type": "application/json"},
        json_body={
            "batch": [
                {
                    "id": str(uuid4()),
                    "timestamp": timestamp,
                    "type": "trace-create",
                    "body": {
                        "id": trace_id,
                        "timestamp": timestamp,
                        "environment": "blackbox",
                        "name": f"annotation-trace-{uuid4().hex[:8]}",
                    },
                }
            ]
        },
        timeout_seconds=60.0,
    )
    assert ingestion_response.status_code in {200, 207}
    assert ingestion_response.json()["errors"] == []

    create_score_config_response = langfuse_live_context.public_request(
        "POST",
        "/api/public/score-configs",
        headers={"Content-Type": "application/json"},
        json_body={
            "name": score_config_name,
            "dataType": "NUMERIC",
            "minValue": 0,
            "maxValue": 1,
            "description": "Blackbox annotation queue score config",
        },
    )
    assert create_score_config_response.status_code == 200
    created_score_config_payload = create_score_config_response.json()
    try:
        score_config_id = created_score_config_payload["id"]
        logger.info(
            "Created Langfuse score config payload=%s",
            created_score_config_payload,
        )

        create_queue_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/annotation-queues",
            headers={"Content-Type": "application/json"},
            json_body={
                "name": queue_name,
                "description": "Live blackbox annotation coverage",
                "scoreConfigIds": [score_config_id],
            },
        )
        assert create_queue_response.status_code == 200
        created_queue_payload = create_queue_response.json()
        queue_id = created_queue_payload["id"]

        get_queue_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/annotation-queues/{queue_id}",
        )
        assert get_queue_response.status_code == 200
        logger.info(
            "Created Langfuse annotation queue queue=%s get=%s",
            created_queue_payload,
            get_queue_response.json(),
        )

        create_item_response = langfuse_live_context.public_request(
            "POST",
            f"/api/public/annotation-queues/{queue_id}/items",
            headers={"Content-Type": "application/json"},
            json_body={
                "objectId": trace_id,
                "objectType": "TRACE",
            },
        )
        assert create_item_response.status_code == 200
        created_item_payload = create_item_response.json()
        queue_item_id = created_item_payload["id"]

        list_items_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/annotation-queues/{queue_id}/items?limit=20",
        )
        get_item_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/annotation-queues/{queue_id}/items/{queue_item_id}",
        )
        assert list_items_response.status_code == 200
        assert get_item_response.status_code == 200

        update_item_response = langfuse_live_context.public_request(
            "PATCH",
            f"/api/public/annotation-queues/{queue_id}/items/{queue_item_id}",
            headers={"Content-Type": "application/json"},
            json_body={"status": "COMPLETED"},
        )
        assert update_item_response.status_code == 200

        assign_response = langfuse_live_context.public_request(
            "POST",
            f"/api/public/annotation-queues/{queue_id}/assignments",
            headers={"Content-Type": "application/json"},
            json_body={"userId": langfuse_live_context.user_id},
        )
        unassign_response = langfuse_live_context.public_request(
            "DELETE",
            f"/api/public/annotation-queues/{queue_id}/assignments",
            headers={"Content-Type": "application/json"},
            json_body={"userId": langfuse_live_context.user_id},
        )
        assert assign_response.status_code == 200
        assert unassign_response.status_code == 200
        logger.info(
            "Langfuse annotation queue list=%s item=%s updated=%s assign=%s unassign=%s",
            list_items_response.json(),
            get_item_response.json(),
            update_item_response.json(),
            assign_response.json(),
            unassign_response.json(),
        )
    finally:
        if queue_id is not None and queue_item_id is not None:
            delete_item_response = langfuse_live_context.public_request(
                "DELETE",
                f"/api/public/annotation-queues/{queue_id}/items/{queue_item_id}",
            )
            assert delete_item_response.status_code == 200
        if score_config_id is not None:
            archive_score_config_response = langfuse_live_context.public_request(
                "PATCH",
                f"/api/public/score-configs/{score_config_id}",
                headers={"Content-Type": "application/json"},
                json_body={"isArchived": True},
            )
            assert archive_score_config_response.status_code == 200
        delete_trace_response = langfuse_live_context.public_request(
            "DELETE",
            f"/api/public/traces/{trace_id}",
        )
        assert delete_trace_response.status_code == 200


def test_langfuse_public_dataset_runs_and_prompt_version_label_management_live_roundtrip(
    langfuse_live_context,
) -> None:
    dataset_name = f"bbx-run-dataset-{uuid4().hex[:10]}"
    run_name = f"bbx-run-{uuid4().hex[:10]}"
    prompt_name = f"bbx-versioned-prompt-{uuid4().hex[:10]}"
    trace_id = f"trace-{uuid4().hex[:12]}"
    dataset_item_id: str | None = None
    prompt_created = False
    run_created = False

    logger.info(
        "Creating Langfuse dataset run and versioned prompt dataset_name=%s run_name=%s prompt_name=%s",
        dataset_name,
        run_name,
        prompt_name,
    )

    try:
        create_dataset_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/v2/datasets",
            headers={"Content-Type": "application/json"},
            json_body={
                "name": dataset_name,
                "description": "Live blackbox dataset-run coverage",
                "metadata": {"suite": "pytest", "component": "langfuse", "surface": "dataset-runs"},
            },
        )
        assert create_dataset_response.status_code == 200
        created_dataset_payload = create_dataset_response.json()

        create_item_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/dataset-items",
            headers={"Content-Type": "application/json"},
            json_body={
                "datasetName": dataset_name,
                "input": {"question": "Where does Task Center keep task state?"},
                "expectedOutput": {"answer": "Task Center keeps task state in its database."},
                "metadata": {"suite": "pytest", "kind": "dataset-run-item"},
            },
        )
        assert create_item_response.status_code == 200
        created_item_payload = create_item_response.json()
        dataset_item_id = created_item_payload["id"]

        trace_ingestion_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/ingestion",
            headers={"Content-Type": "application/json"},
            json_body={
                "batch": [
                    {
                        "id": str(uuid4()),
                        "timestamp": "2026-03-21T09:00:00Z",
                        "type": "trace-create",
                        "body": {
                            "id": trace_id,
                            "timestamp": "2026-03-21T09:00:00Z",
                            "environment": "blackbox",
                            "name": f"dataset-run-trace-{uuid4().hex[:8]}",
                            "input": {"dataset": dataset_name, "run": run_name},
                            "output": {"status": "completed"},
                        },
                    }
                ]
            },
            timeout_seconds=60.0,
        )
        assert trace_ingestion_response.status_code in {200, 207}
        assert trace_ingestion_response.json()["errors"] == []

        create_run_item_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/dataset-run-items",
            headers={"Content-Type": "application/json"},
            json_body={
                "runName": run_name,
                "runDescription": "Live blackbox dataset run coverage",
                "metadata": {"suite": "pytest", "component": "langfuse", "phase": "experiment"},
                "datasetItemId": dataset_item_id,
                "traceId": trace_id,
            },
        )
        assert create_run_item_response.status_code == 200
        run_created = True
        created_run_item_payload = create_run_item_response.json()
        logger.info("Created Langfuse dataset run item payload=%s", created_run_item_payload)

        run_detail_payload = _wait_for_dataset_run_materialization(
            langfuse_live_context,
            dataset_name=dataset_name,
            run_name=run_name,
            expected_item_count=1,
        )

        list_runs_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/datasets/{dataset_name}/runs?limit=20",
        )
        list_run_items_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/dataset-run-items?datasetId={created_dataset_payload['id']}&runName={run_name}&limit=20",
        )
        assert list_runs_response.status_code == 200
        assert list_run_items_response.status_code == 200
        logger.info(
            "Langfuse dataset runs list=%s run_detail=%s run_items=%s",
            list_runs_response.json(),
            run_detail_payload,
            list_run_items_response.json(),
        )

        assert list_runs_response.json()["data"][0]["name"] == run_name
        assert run_detail_payload["name"] == run_name
        assert run_detail_payload["datasetName"] == dataset_name
        assert run_detail_payload["datasetRunItems"][0]["id"] == created_run_item_payload["id"]
        assert run_detail_payload["datasetRunItems"][0]["datasetItemId"] == dataset_item_id
        assert run_detail_payload["datasetRunItems"][0]["traceId"] == trace_id
        assert list_run_items_response.json()["data"][0]["id"] == created_run_item_payload["id"]

        create_prompt_v1_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/v2/prompts",
            headers={"Content-Type": "application/json"},
            json_body={
                "name": prompt_name,
                "prompt": "Summarize {{document}} in one sentence.",
                "labels": ["production"],
                "tags": ["blackbox", "pytest", "versioned"],
                "commitMessage": "Create prompt version 1",
            },
        )
        assert create_prompt_v1_response.status_code in {200, 201}
        create_prompt_v2_response = langfuse_live_context.public_request(
            "POST",
            "/api/public/v2/prompts",
            headers={"Content-Type": "application/json"},
            json_body={
                "name": prompt_name,
                "prompt": "Summarize {{document}} in two concise bullet points.",
                "labels": ["candidate"],
                "tags": ["blackbox", "pytest", "versioned"],
                "commitMessage": "Create prompt version 2",
            },
        )
        assert create_prompt_v2_response.status_code in {200, 201}
        prompt_created = True

        patch_prompt_version_response = langfuse_live_context.public_request(
            "PATCH",
            f"/api/public/v2/prompts/{prompt_name}/versions/1",
            headers={"Content-Type": "application/json"},
            json_body={"newLabels": ["stable"]},
        )
        assert patch_prompt_version_response.status_code == 200

        get_stable_prompt_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/v2/prompts/{prompt_name}?label=stable",
        )
        get_candidate_prompt_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/v2/prompts/{prompt_name}?label=candidate",
        )
        list_prompts_response = langfuse_live_context.public_request(
            "GET",
            f"/api/public/v2/prompts?name={prompt_name}",
        )
        assert get_stable_prompt_response.status_code == 200
        assert get_candidate_prompt_response.status_code == 200
        assert list_prompts_response.status_code == 200
        logger.info(
            "Langfuse prompt versions patched=%s stable=%s candidate=%s listing=%s",
            patch_prompt_version_response.json(),
            get_stable_prompt_response.json(),
            get_candidate_prompt_response.json(),
            list_prompts_response.json(),
        )

        assert patch_prompt_version_response.json()["version"] == 1
        assert "stable" in patch_prompt_version_response.json()["labels"]
        assert get_stable_prompt_response.json()["version"] == 1
        assert get_stable_prompt_response.json()["prompt"] == "Summarize {{document}} in one sentence."
        assert get_candidate_prompt_response.json()["version"] == 2
        assert get_candidate_prompt_response.json()["prompt"] == "Summarize {{document}} in two concise bullet points."
        listed_prompt_family = list_prompts_response.json()["data"][0]
        assert listed_prompt_family["name"] == prompt_name
        assert set(listed_prompt_family["versions"]) >= {1, 2}
        assert {"stable", "candidate", "production"} <= set(listed_prompt_family["labels"])

        delete_run_response = langfuse_live_context.public_request(
            "DELETE",
            f"/api/public/datasets/{dataset_name}/runs/{run_name}",
        )
        assert delete_run_response.status_code == 200
        assert delete_run_response.json()["message"]
        run_created = False
    finally:
        if run_created:
            delete_run_response = langfuse_live_context.public_request(
                "DELETE",
                f"/api/public/datasets/{dataset_name}/runs/{run_name}",
            )
            assert delete_run_response.status_code == 200
        if dataset_item_id is not None:
            delete_item_response = langfuse_live_context.public_request(
                "DELETE",
                f"/api/public/dataset-items/{dataset_item_id}",
            )
            assert delete_item_response.status_code == 200
        if prompt_created:
            delete_prompt_response = langfuse_live_context.public_request(
                "DELETE",
                f"/api/public/v2/prompts/{prompt_name}",
            )
            assert delete_prompt_response.status_code == 204
        delete_trace_response = langfuse_live_context.public_request(
            "DELETE",
            f"/api/public/traces/{trace_id}",
        )
        assert delete_trace_response.status_code == 200


def test_langfuse_public_llm_connection_default_eval_model_and_eval_job_roundtrip(
    langfuse_live_context,
    blackbox_stack,
) -> None:
    provider_name = f"bbx-eval-llm-{uuid4().hex[:10]}"
    template_name = f"bbx-eval-template-{uuid4().hex[:10]}"
    score_name = f"bbx-eval-score-{uuid4().hex[:10]}"
    referer = f"/project/{langfuse_live_context.project_id}/evaluators"

    logger.info(
        "Configuring Langfuse eval LLM connection provider=%s project_id=%s",
        provider_name,
        langfuse_live_context.project_id,
    )

    put_connection_response = langfuse_live_context.public_request(
        "PUT",
        "/api/public/llm-connections",
        headers={"Content-Type": "application/json"},
        json_body={
            "provider": provider_name,
            "adapter": "openai",
            "secretKey": blackbox_stack.env("LITELLM_MASTER_KEY"),
            "baseURL": "http://litellm:4000/v1",
            "customModels": ["fast"],
            "withDefaultModels": False,
        },
        timeout_seconds=60.0,
    )
    assert put_connection_response.status_code in {200, 201}
    created_connection_payload = put_connection_response.json()
    logger.info(
        "Created Langfuse LLM connection status=%s payload=%s",
        put_connection_response.status_code,
        created_connection_payload,
    )
    assert created_connection_payload["provider"] == provider_name
    assert created_connection_payload["adapter"] == "openai"

    list_connections_response = langfuse_live_context.public_request(
        "GET",
        "/api/public/llm-connections?page=1&limit=100",
    )
    assert list_connections_response.status_code == 200
    listed_connections_payload = list_connections_response.json()
    logger.info("Langfuse LLM connection list payload=%s", listed_connections_payload)
    assert any(item["provider"] == provider_name for item in listed_connections_payload["data"])

    csrf_response = langfuse_live_context.request("GET", "/api/auth/csrf")
    csrf_response.raise_for_status()
    csrf_token = csrf_response.json()["csrfToken"]
    refresh_login_response = langfuse_live_context.request(
        "POST",
        "/api/auth/callback/credentials",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": langfuse_live_context.base_url,
            "Referer": f"{langfuse_live_context.base_url}{referer}",
        },
        data=urlencode(
            {
                "email": langfuse_live_context.email,
                "password": langfuse_live_context.password,
                "callbackUrl": referer,
                "csrfToken": csrf_token,
                "json": "true",
            }
        ),
        timeout_seconds=60.0,
    )
    refresh_login_response.raise_for_status()
    refreshed_session_response = langfuse_live_context.request("GET", "/api/auth/session")
    refreshed_session_response.raise_for_status()
    refreshed_session_payload = refreshed_session_response.json()
    logger.info(
        "Refreshed Langfuse login before eval routes status=%s session=%s",
        refresh_login_response.status_code,
        refreshed_session_payload,
    )

    observation_evals_enabled = (
        refreshed_session_payload.get("user", {})
        .get("featureFlags", {})
        .get("observationEvals", False)
    )
    logger.info(
        "Langfuse eval feature gate project_id=%s plan=%s observationEvals=%s",
        langfuse_live_context.project_id,
        refreshed_session_payload.get("user", {}).get("plan"),
        observation_evals_enabled,
    )

    if not observation_evals_enabled:
        gated_response = langfuse_live_context.request(
            "POST",
            "/api/trpc/defaultLlmModel.upsertDefaultModel",
            headers={
                "Content-Type": "application/json",
                "Origin": langfuse_live_context.base_url,
                "Referer": f"{langfuse_live_context.base_url}{referer}",
            },
            json_body={
                "json": {
                    "projectId": langfuse_live_context.project_id,
                    "provider": provider_name,
                    "adapter": "openai",
                    "model": "fast",
                    "modelParams": {},
                }
            },
        )
        logger.info(
            "Langfuse eval route is feature-gated in this environment status=%s body=%s",
            gated_response.status_code,
            gated_response.text,
        )
        assert gated_response.status_code == 403
        return

    upsert_default_model_payload = langfuse_live_context.trpc_json(
        "defaultLlmModel.upsertDefaultModel",
        {
            "projectId": langfuse_live_context.project_id,
            "provider": provider_name,
            "adapter": "openai",
            "model": "fast",
            "modelParams": {},
        },
        referer=referer,
    )
    fetch_default_model_payload = langfuse_live_context.trpc_json(
        "defaultLlmModel.fetchDefaultModel",
        {"projectId": langfuse_live_context.project_id},
        referer=referer,
    )
    logger.info(
        "Langfuse default eval model upserted=%s fetched=%s",
        upsert_default_model_payload,
        fetch_default_model_payload,
    )
    assert upsert_default_model_payload["provider"] == provider_name
    assert upsert_default_model_payload["model"] == "fast"
    assert fetch_default_model_payload["provider"] == provider_name
    assert fetch_default_model_payload["model"] == "fast"

    created_template_payload = langfuse_live_context.trpc_json(
        "evals.createTemplate",
        {
            "projectId": langfuse_live_context.project_id,
            "name": template_name,
            "prompt": "Question: {{question}}\nAnswer: {{answer}}\nReturn score and reasoning.",
            "provider": None,
            "model": None,
            "modelParams": {},
            "vars": ["question", "answer"],
            "outputSchema": {"score": "0-1", "reasoning": "Why"},
        },
        referer=referer,
    )
    template_id = created_template_payload["id"]
    fetched_template_payload = langfuse_live_context.trpc_json(
        "evals.templateById",
        {
            "projectId": langfuse_live_context.project_id,
            "id": template_id,
        },
        referer=referer,
    )
    logger.info(
        "Langfuse eval template created=%s fetched=%s",
        created_template_payload,
        fetched_template_payload,
    )
    assert fetched_template_payload["id"] == template_id
    assert fetched_template_payload["name"] == template_name
    assert fetched_template_payload["prompt"] == "Question: {{question}}\nAnswer: {{answer}}\nReturn score and reasoning."

    created_job_payload = langfuse_live_context.trpc_json(
        "evals.createJob",
        {
            "projectId": langfuse_live_context.project_id,
            "evalTemplateId": template_id,
            "scoreName": score_name,
            "target": "trace",
            "filter": [],
            "mapping": [
                {
                    "templateVariable": "question",
                    "langfuseObject": "trace",
                    "selectedColumnId": "input",
                },
                {
                    "templateVariable": "answer",
                    "langfuseObject": "trace",
                    "selectedColumnId": "output",
                },
            ],
            "sampling": 1,
            "delay": 0,
            "timeScope": ["NEW"],
            "status": "ACTIVE",
        },
        referer=referer,
    )
    job_configs_payload = langfuse_live_context.trpc_json(
        "evals.jobConfigsByTemplateName",
        {
            "projectId": langfuse_live_context.project_id,
            "evalTemplateName": template_name,
        },
        referer=referer,
    )
    logger.info(
        "Langfuse eval job created=%s listed=%s",
        created_job_payload,
        job_configs_payload,
    )

    assert created_job_payload["id"]
    matching_job = next(
        item for item in job_configs_payload["evaluators"] if item["id"] == created_job_payload["id"]
    )
    assert matching_job["scoreName"] == score_name
    assert matching_job["targetObject"] == "trace"
    assert matching_job["status"] == "ACTIVE"


def test_langfuse_feedback_endpoint_is_reachable_and_returns_a_structured_error_without_slack_webhook(
    blackbox_stack,
) -> None:
    feedback_response = blackbox_stack.request(
        "POST",
        "http://127.0.0.1:3100/api/feedback",
        headers={
            "Content-Type": "application/json",
            "Origin": "http://pytest.example",
        },
        json_body={
            "source": "pytest-blackbox",
            "message": "feedback reachability smoke test",
        },
    )
    logger.info(
        "Langfuse feedback endpoint status=%s headers=%s body=%s",
        feedback_response.status_code,
        dict(feedback_response.headers),
        feedback_response.text,
    )

    assert feedback_response.status_code in {200, 500}
    assert feedback_response.headers.get("access-control-allow-origin") == "*"
    assert feedback_response.json()["status"] in {"OK", "Error"}
