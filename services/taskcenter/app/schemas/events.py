from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .entities import EntityResponse


class ObservationEnvelope(BaseModel):
    source_component: str
    source_object_type: str
    event_type: str
    workspace_id: UUID
    actor_ref: str | None = None
    source_native_id: str | None = None
    display_name: str | None = None
    secondary_identifiers_json: dict[str, Any] = Field(default_factory=dict)
    deep_link: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)
    raw_ref: str | None = None
    observed_at: datetime


class EventResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    source_component: str
    source_object_type: str
    event_type: str
    actor_id: UUID | None = None
    actor_ref: str | None = None
    source_native_id: str | None = None
    display_name: str | None = None
    deep_link: str | None = None
    payload_json: dict[str, Any]
    raw_ref: str | None = None
    observed_at: datetime
    ingested_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EventLinkedEntityResponse(BaseModel):
    entity: EntityResponse
    role: str


class EventDetailResponse(BaseModel):
    event: EventResponse
    entities: list[EventLinkedEntityResponse]
