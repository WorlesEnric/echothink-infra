from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ActorCreate(BaseModel):
    workspace_id: UUID
    actor_kind: str
    external_id: str | None = None
    display_name: str
    email: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class ActorUpdate(BaseModel):
    workspace_id: UUID | None = None
    actor_kind: str | None = None
    external_id: str | None = None
    display_name: str | None = None
    email: str | None = None
    metadata_json: dict[str, Any] | None = None


class ActorResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    actor_kind: str
    external_id: str | None = None
    display_name: str
    email: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
