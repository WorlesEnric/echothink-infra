from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import UUID

import httpx

from ..config import settings


logger = logging.getLogger(__name__)

GraphitiResponse = dict[str, Any]


ONTOLOGY_TO_GRAPHITI_LABEL = {
    "document": "Document",
    "workflow": "Workflow",
    "database_table": "DatabaseTable",
    "database_schema": "DatabaseSchema",
    "issue": "Issue",
    "merge_request": "MergeRequest",
    "task": "Task",
    "task_run": "TaskRun",
    "approval": "Approval",
    "artifact": "Artifact",
}


EDGE_TO_GRAPHITI_RELATION = {
    "mentions": "MENTIONS",
    "reads_from": "READS_FROM",
    "writes_to": "WRITES_TO",
    "depends_on": "DEPENDS_ON",
    "derived_from": "DERIVED_FROM",
}


class SupportsProjectedEntity(Protocol):
    id: UUID
    ontology_type: str
    canonical_name: str
    canonical_summary: str | None
    metadata_json: Mapping[str, Any] | None


class SupportsProjectedEvent(Protocol):
    id: UUID
    source_component: str
    event_type: str
    display_name: str | None
    payload_json: Mapping[str, Any] | None
    observed_at: datetime


class GraphitiProjector:
    def __init__(self, base_url: str | None = None, timeout: float = 30.0) -> None:
        self.base_url = (base_url or settings.GRAPHITI_URL).rstrip("/")
        self.timeout = timeout

    @asynccontextmanager
    async def _client(self) -> AsyncIterator[httpx.AsyncClient]:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout) as client:
            yield client

    async def close(self) -> None:
        return None

    async def _post_json(
        self,
        path: str,
        payload: Mapping[str, Any],
        *,
        operation: str,
        context: str,
    ) -> GraphitiResponse | None:
        try:
            async with self._client() as client:
                response = await client.post(path, json=dict(payload))
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            response_text = exc.response.text.strip()
            logger.error(
                "Graphiti %s failed for %s with status %s: %s",
                operation,
                context,
                exc.response.status_code,
                response_text or str(exc),
            )
            return None
        except httpx.HTTPError as exc:
            logger.error("Graphiti %s failed for %s: %s", operation, context, exc)
            return None
        except Exception:
            logger.exception("Unexpected Graphiti %s failure for %s", operation, context)
            return None

        try:
            data = response.json()
        except ValueError:
            logger.error("Graphiti %s returned non-JSON response for %s", operation, context)
            return None

        if isinstance(data, dict):
            return data

        return {"result": data}

    @staticmethod
    def _normalize_datetime(value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _entity_name(canonical_name: str, entity_id: UUID) -> str:
        return canonical_name.strip() or str(entity_id)

    @staticmethod
    def _episode_content(event: SupportsProjectedEvent, entity_name: str) -> str:
        display_name = event.display_name or entity_name
        parts = [f"{event.source_component} {event.event_type}: {display_name}"]
        payload = event.payload_json or {}

        if isinstance(payload, Mapping):
            summary_fields = {
                key: value
                for key, value in payload.items()
                if key not in {"raw", "body"} and isinstance(value, (str, int, float, bool))
            }
            if summary_fields:
                parts.append(json.dumps(summary_fields, default=str, sort_keys=True))

        return " | ".join(parts)

    async def project_entity(
        self,
        entity_id: UUID,
        ontology_type: str,
        canonical_name: str,
        canonical_summary: str | None,
        metadata: Mapping[str, Any] | None,
    ) -> GraphitiResponse | None:
        label = ONTOLOGY_TO_GRAPHITI_LABEL.get(ontology_type, "Entity")
        payload = {
            "name": self._entity_name(canonical_name, entity_id),
            "entity_type": label,
            "summary": canonical_summary or "",
            "uuid": str(entity_id),
            "attributes": dict(metadata or {}),
        }
        return await self._post_json(
            "/v1/entities",
            payload,
            operation="entity upsert",
            context=f"entity={entity_id}",
        )

    async def project_episode(
        self,
        entity_id: UUID,
        event_id: UUID,
        source_component: str,
        event_type: str,
        display_name: str | None,
        content: str,
        observed_at: datetime,
    ) -> GraphitiResponse | None:
        observed_at_utc = self._normalize_datetime(observed_at)
        payload = {
            "name": display_name or f"{source_component}.{event_type}",
            "content": content,
            "source": source_component,
            "source_description": f"{source_component} {event_type} event",
            "entity_uuid": str(entity_id),
            "event_uuid": str(event_id),
            "timestamp": observed_at_utc.isoformat(),
            "reference_time": observed_at_utc.isoformat(),
        }
        return await self._post_json(
            "/v1/episodes",
            payload,
            operation="episode projection",
            context=f"event={event_id} entity={entity_id}",
        )

    async def project_relation(
        self,
        source_entity_id: UUID,
        target_entity_id: UUID,
        edge_kind: str,
        valid_at: datetime,
        invalid_at: datetime | None = None,
    ) -> GraphitiResponse | None:
        payload: dict[str, Any] = {
            "source_uuid": str(source_entity_id),
            "target_uuid": str(target_entity_id),
            "relation_type": EDGE_TO_GRAPHITI_RELATION.get(edge_kind, edge_kind.upper()),
            "valid_at": self._normalize_datetime(valid_at).isoformat(),
        }
        if invalid_at is not None:
            payload["invalid_at"] = self._normalize_datetime(invalid_at).isoformat()

        return await self._post_json(
            "/v1/relations",
            payload,
            operation="relation projection",
            context=(
                f"source={source_entity_id} target={target_entity_id} relation={payload['relation_type']}"
            ),
        )

    async def project_event(
        self,
        entity: SupportsProjectedEntity,
        event: SupportsProjectedEvent,
    ) -> GraphitiResponse | None:
        try:
            entity_name = self._entity_name(entity.canonical_name, entity.id)

            await self.project_entity(
                entity_id=entity.id,
                ontology_type=entity.ontology_type,
                canonical_name=entity_name,
                canonical_summary=entity.canonical_summary,
                metadata=entity.metadata_json,
            )

            return await self.project_episode(
                entity_id=entity.id,
                event_id=event.id,
                source_component=event.source_component,
                event_type=event.event_type,
                display_name=event.display_name,
                content=self._episode_content(event, entity_name),
                observed_at=event.observed_at,
            )
        except Exception:
            logger.exception(
                "Graphiti event projection failed for entity=%s event=%s",
                getattr(entity, "id", "unknown"),
                getattr(event, "id", "unknown"),
            )
            return None
