import logging
from datetime import timezone
from uuid import uuid4

import pytest

from app.adapters.outline import OutlineAdapter


logger = logging.getLogger("tests.outline_adapter")


@pytest.mark.unit
def test_outline_adapter_normalizes_document_update_payload() -> None:
    workspace_id = uuid4()
    payload = {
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
    }

    logger.info("Normalizing Outline documents.update webhook payload")
    envelopes = OutlineAdapter().normalize(payload)

    assert len(envelopes) == 1
    envelope = envelopes[0]
    logger.info(
        "Envelope normalized to source_object_type=%s event_type=%s native_id=%s",
        envelope.source_object_type,
        envelope.event_type,
        envelope.source_native_id,
    )
    assert envelope.source_component == "outline"
    assert envelope.source_object_type == "document"
    assert envelope.event_type == "updated"
    assert envelope.workspace_id == workspace_id
    assert envelope.source_native_id == "doc-123"
    assert envelope.display_name == "Architecture Notes"
    assert envelope.secondary_identifiers_json == {
        "slug": "architecture-notes",
        "collection_id": "collection-9",
    }
    assert envelope.deep_link == "https://outline.local/doc-123"
    assert envelope.observed_at.tzinfo == timezone.utc
