import logging
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.litellm_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra, pytest.mark.infra_focus]


def _admin_headers(master_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {master_key}"}


def _chat_completion(
    blackbox_stack,
    *,
    master_key: str,
    model: str,
    expected_text: str,
):
    response = blackbox_stack.request(
        "POST",
        "http://127.0.0.1:4000/v1/chat/completions",
        headers={
            **_admin_headers(master_key),
            "Content-Type": "application/json",
        },
        json_body={
            "model": model,
            "messages": [{"role": "user", "content": f"Reply with exactly {expected_text}"}],
            "temperature": 0,
        },
        timeout_seconds=180.0,
    )
    assert response.status_code == 200
    return response.json()


def test_litellm_readiness_and_model_catalog_are_available(blackbox_stack) -> None:
    master_key = blackbox_stack.env("LITELLM_MASTER_KEY")
    logger.info("Checking LiteLLM readiness probe and global model catalog")

    readiness_response = blackbox_stack.request("GET", "http://127.0.0.1:4000/health/readiness")
    models_response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:4000/models",
        headers=_admin_headers(master_key),
    )
    models_payload = models_response.json()
    model_ids = {item["id"] for item in models_payload["data"]}
    logger.info("LiteLLM currently exposes models=%s", sorted(model_ids))

    assert readiness_response.status_code == 200
    assert {"fast", "cost-effective", "embedding"}.issubset(model_ids)


def test_litellm_can_generate_a_scoped_api_key_and_use_it(blackbox_stack) -> None:
    master_key = blackbox_stack.env("LITELLM_MASTER_KEY")
    logger.info("Generating a scoped LiteLLM key limited to the fast router group")

    generate_response = blackbox_stack.request(
        "POST",
        "http://127.0.0.1:4000/key/generate",
        headers=_admin_headers(master_key),
        json_body={
            "models": ["fast"],
            "metadata": {"user": f"blackbox-{uuid4().hex[:8]}"},
            "max_budget": 1,
            "budget_duration": "30d",
        },
    )
    generate_payload = generate_response.json()
    generated_key = generate_payload["key"]
    logger.info(
        "Generated key_prefix=%s models=%s budget=%s",
        generated_key[:10],
        generate_payload["models"],
        generate_payload["max_budget"],
    )

    assert generate_response.status_code == 200
    assert generate_payload["models"] == ["fast"]

    logger.info("Using the freshly generated scoped key against /v1/models")
    scoped_models_response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:4000/v1/models",
        headers={"Authorization": f"Bearer {generated_key}"},
    )
    scoped_models_payload = scoped_models_response.json()
    logger.info("Scoped key can see models=%s", scoped_models_payload["data"])

    assert scoped_models_response.status_code == 200
    assert scoped_models_payload["data"] == [
        {
            "id": "fast",
            "object": "model",
            "created": 1677610602,
            "owned_by": "openai",
        }
    ]


def test_litellm_live_completion_and_embedding_roundtrip_succeeds_against_configured_upstreams(
    blackbox_stack,
) -> None:
    master_key = blackbox_stack.env("LITELLM_MASTER_KEY")
    logger.info(
        "Calling live LiteLLM completion and embedding endpoints to confirm the configured "
        "DeepSeek and DashScope upstreams are both reachable"
    )

    completion_response = blackbox_stack.request(
        "POST",
        "http://127.0.0.1:4000/v1/chat/completions",
        headers={
            **_admin_headers(master_key),
            "Content-Type": "application/json",
        },
        json_body={
            "model": "fast",
            "messages": [{"role": "user", "content": "Reply with exactly PING"}],
            "temperature": 0,
        },
        timeout_seconds=180.0,
    )
    embedding_response = blackbox_stack.request(
        "POST",
        "http://127.0.0.1:4000/v1/embeddings",
        headers={
            **_admin_headers(master_key),
            "Content-Type": "application/json",
        },
        json_body={
            "model": "text-embedding-3-small",
            "input": "outline architecture",
            "encoding_format": "float",
        },
        timeout_seconds=180.0,
    )
    logger.info(
        "LiteLLM live completion status=%s body=%s embedding status=%s body=%s",
        completion_response.status_code,
        completion_response.text[:800],
        embedding_response.status_code,
        embedding_response.text[:800],
    )

    assert completion_response.status_code == 200
    completion_payload = completion_response.json()
    assert completion_payload["choices"][0]["message"]["content"].strip() == "PING"

    assert embedding_response.status_code == 200
    embedding_payload = embedding_response.json()
    assert embedding_payload["data"][0]["embedding"]
    assert len(embedding_payload["data"][0]["embedding"]) > 100


def test_litellm_high_quality_and_code_groups_fail_over_to_live_cost_effective_backend(
    blackbox_stack,
) -> None:
    master_key = blackbox_stack.env("LITELLM_MASTER_KEY")
    logger.info(
        "Calling LiteLLM high-quality/code groups and verifying they fail over to the reachable "
        "DeepSeek-backed route when the premium upstreams are unavailable in this local stack"
    )

    high_quality_payload = _chat_completion(
        blackbox_stack,
        master_key=master_key,
        model="high-quality",
        expected_text="HIGH_QUALITY_OK",
    )
    code_payload = _chat_completion(
        blackbox_stack,
        master_key=master_key,
        model="code",
        expected_text="CODE_OK",
    )
    logger.info(
        "LiteLLM fallback results high_quality_model=%s high_quality_answer=%s code_model=%s code_answer=%s",
        high_quality_payload.get("model"),
        high_quality_payload["choices"][0]["message"]["content"],
        code_payload.get("model"),
        code_payload["choices"][0]["message"]["content"],
    )

    assert high_quality_payload["choices"][0]["message"]["content"].strip() == "HIGH_QUALITY_OK"
    assert code_payload["choices"][0]["message"]["content"].strip() == "CODE_OK"
    assert high_quality_payload["model"] == "deepseek-chat"
    assert code_payload["model"] == "deepseek-chat"
