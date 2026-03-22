from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


AcceptanceCheckType = Literal[
    "test_command",
    "expected_artifact",
    "publish_target",
    "human_review",
    "best_effort_note",
]


class TaskCreate(BaseModel):
    workspace_id: UUID
    parent_task_id: UUID | None = None
    title: str
    objective: str | None = None
    task_type: str | None = None
    state: str = "draft"
    priority: int = 0
    risk_level: str | None = None
    requested_by_actor_id: UUID | None = None
    assigned_to_actor_id: UUID | None = None
    assigned_execution_family: str | None = None
    success_mode: str = "best_effort"
    approval_policy: str | None = None
    due_at: datetime | None = None
    schedule_policy_json: dict[str, Any] = Field(default_factory=dict)
    context_json: dict[str, Any] = Field(default_factory=dict)


class TaskUpdate(BaseModel):
    workspace_id: UUID | None = None
    parent_task_id: UUID | None = None
    title: str | None = None
    objective: str | None = None
    task_type: str | None = None
    state: str | None = None
    priority: int | None = None
    risk_level: str | None = None
    requested_by_actor_id: UUID | None = None
    assigned_to_actor_id: UUID | None = None
    assigned_execution_family: str | None = None
    success_mode: str | None = None
    approval_policy: str | None = None
    due_at: datetime | None = None
    schedule_policy_json: dict[str, Any] | None = None
    context_json: dict[str, Any] | None = None


class TaskResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    parent_task_id: UUID | None = None
    title: str
    objective: str | None = None
    task_type: str | None = None
    state: str
    priority: int
    risk_level: str | None = None
    requested_by_actor_id: UUID | None = None
    assigned_to_actor_id: UUID | None = None
    assigned_execution_family: str | None = None
    success_mode: str
    approval_policy: str | None = None
    due_at: datetime | None = None
    schedule_policy_json: dict[str, Any]
    context_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TaskEntityLinkCreate(BaseModel):
    entity_id: UUID
    relationship: str = "related"


class TaskEntityLinkResponse(BaseModel):
    id: UUID
    task_id: UUID
    entity_id: UUID
    relationship: str

    model_config = ConfigDict(from_attributes=True)


class TaskEdgeCreate(BaseModel):
    target_task_id: UUID
    edge_kind: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class TaskEdgeResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    source_task_id: UUID
    target_task_id: UUID
    edge_kind: str
    metadata_json: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TaskMessageCreate(BaseModel):
    actor_id: UUID | None = None
    message_type: str
    content: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class TaskMessageResponse(BaseModel):
    id: UUID
    task_id: UUID
    actor_id: UUID | None = None
    message_type: str
    content: str
    metadata_json: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AcceptanceSpecCreate(BaseModel):
    check_type: AcceptanceCheckType
    check_name: str
    check_config_json: dict[str, Any] = Field(default_factory=dict)
    required: bool = True
    ordinal: int = 0


class AcceptanceSpecResponse(BaseModel):
    id: UUID
    task_id: UUID
    check_type: str
    check_name: str
    check_config_json: dict[str, Any]
    required: bool
    ordinal: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AcceptanceResultCreate(BaseModel):
    spec_id: UUID
    passed: bool | None = None
    result_data_json: dict[str, Any] = Field(default_factory=dict)
    evaluated_by_actor_id: UUID | None = None


class AcceptanceResultResponse(BaseModel):
    id: UUID
    spec_id: UUID
    task_id: UUID
    passed: bool | None = None
    result_data_json: dict[str, Any]
    evaluated_by_actor_id: UUID | None = None
    evaluated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TaskDetailResponse(BaseModel):
    task: TaskResponse
    entities: list[TaskEntityLinkResponse]
    edges: list[TaskEdgeResponse]
    messages: list[TaskMessageResponse]


class TaskDagResponse(BaseModel):
    root_task_id: UUID
    nodes: list[TaskResponse]
    edges: list[TaskEdgeResponse]
