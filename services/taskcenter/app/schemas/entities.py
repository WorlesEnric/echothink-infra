from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EntityCreate(BaseModel):
    workspace_id: UUID
    ontology_type: str
    canonical_name: str
    canonical_summary: str | None = None
    status: str = "active"
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class EntityUpdate(BaseModel):
    workspace_id: UUID | None = None
    ontology_type: str | None = None
    canonical_name: str | None = None
    canonical_summary: str | None = None
    status: str | None = None
    metadata_json: dict[str, Any] | None = None


class EntityResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    ontology_type: str
    canonical_name: str
    canonical_summary: str | None = None
    status: str
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EntityAliasCreate(BaseModel):
    alias_type: str
    alias_value: str
    source_component: str | None = None
    is_primary: bool = False


class EntityAliasResponse(BaseModel):
    id: UUID
    entity_id: UUID
    alias_type: str
    alias_value: str
    source_component: str | None = None
    is_primary: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EntityDetailResponse(BaseModel):
    entity: EntityResponse
    aliases: list[EntityAliasResponse]


class EntitySearchRequest(BaseModel):
    query: str
    workspace_id: UUID
    ontology_type: str | None = None
    limit: int = 20


class EntitySearchResult(BaseModel):
    entity: EntityResponse
    score: float
    matched_field: str
