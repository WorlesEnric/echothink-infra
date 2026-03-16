from __future__ import annotations

from typing import Any

from .base import BaseAdapter
from ..schemas.events import ObservationEnvelope


OUTLINE_EVENT_MAP = {
    "documents.create": ("created", "document"),
    "documents.update": ("updated", "document"),
    "documents.publish": ("published", "document"),
    "documents.delete": ("deleted", "document"),
    "documents.archive": ("archived", "document"),
    "collections.create": ("created", "collection"),
    "collections.update": ("updated", "collection"),
}


class OutlineAdapter(BaseAdapter):
    source_component = "outline"

    def normalize(
        self,
        payload: dict[str, Any],
        headers: dict[str, Any] | None = None,
    ) -> list[ObservationEnvelope]:
        payload = self._as_dict(payload)
        event_name = self._stringify(payload.get("event"))
        normalized_event = OUTLINE_EVENT_MAP.get(event_name or "")
        if normalized_event is None:
            return []

        model = self._as_dict(payload.get("model"))
        event_type, source_object_type = normalized_event

        envelope = ObservationEnvelope(
            source_component=self.source_component,
            source_object_type=source_object_type,
            event_type=event_type,
            workspace_id=self._coerce_workspace_id(payload.get("teamId")),
            actor_ref=self._stringify(payload.get("actorId")),
            source_native_id=self._stringify(model.get("id")),
            display_name=self._stringify(model.get("title") or model.get("name")),
            secondary_identifiers_json=self._clean_dict(
                {
                    "slug": model.get("urlId"),
                    "collection_id": model.get("collectionId"),
                }
            ),
            deep_link=self._stringify(model.get("url")),
            payload_json=dict(payload),
            raw_ref=None,
            observed_at=self._parse_datetime(model.get("updatedAt")),
        )
        return [envelope]
