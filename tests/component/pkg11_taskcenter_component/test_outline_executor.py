import logging

import pytest

from app.services.outline_executor import OutlineExecutor


logger = logging.getLogger("tests.outline_executor")


@pytest.mark.asyncio
@pytest.mark.unit
async def test_outline_executor_normalizes_revision_and_restore_payloads(monkeypatch) -> None:
    calls: list[tuple[str, dict]] = []

    async def fake_post(self, endpoint: str, payload: dict) -> dict:
        logger.info("OutlineExecutor fake_post endpoint=%s payload=%s", endpoint, payload)
        calls.append((endpoint, payload))
        if endpoint == "revisions.list":
            return {"data": [{"id": "rev-1"}, {"id": "rev-2"}]}
        if endpoint == "revisions.info":
            return {"data": {"id": "rev-2", "documentId": "doc-123"}}
        return {"data": {"id": "doc-123"}}

    monkeypatch.setattr(OutlineExecutor, "_post", fake_post)

    executor = OutlineExecutor(token="test-token")
    revisions_result = await executor.execute("revisions.list", {"document_id": "doc-123", "limit": 10})
    revision_result = await executor.execute("revisions.info", {"revision_id": "rev-2"})
    restore_result = await executor.execute(
        "documents.restore",
        {"document_id": "doc-123", "revision_id": "rev-2", "collection_id": "collection-9"},
    )

    assert calls == [
        ("revisions.list", {"document_id": "doc-123", "limit": 10, "documentId": "doc-123"}),
        ("revisions.info", {"revision_id": "rev-2", "id": "rev-2"}),
        (
            "documents.restore",
            {
                "document_id": "doc-123",
                "revision_id": "rev-2",
                "collection_id": "collection-9",
                "id": "doc-123",
                "revisionId": "rev-2",
                "collectionId": "collection-9",
            },
        ),
    ]

    logger.info(
        "Executor summaries history=%s revision=%s restore=%s",
        revisions_result,
        revision_result,
        restore_result,
    )
    assert revisions_result["document_id"] == "doc-123"
    assert revisions_result["revision_count"] == 2
    assert revisions_result["revision_ids"] == ["rev-1", "rev-2"]
    assert revision_result["revision_id"] == "rev-2"
    assert revision_result["document_id"] == "doc-123"
    assert restore_result["document_id"] == "doc-123"
    assert restore_result["revision_id"] == "rev-2"
