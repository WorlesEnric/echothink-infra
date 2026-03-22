from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class IntakeSubtaskCreate(BaseModel):
    key: str
    title: str
    objective: str | None = None
    task_type: str | None = None
    state: str = "ready"
    priority: int = 0
    assigned_execution_family: str | None = None
    approval_policy: str | None = None
    context_json: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class RuntimeIntakeRequest(BaseModel):
    workspace_id: UUID
    title: str
    objective: str | None = None
    task_type: str | None = None
    priority: int = 0
    requested_by_actor_id: UUID | None = None
    assigned_execution_family: str | None = None
    approval_policy: str | None = None
    success_mode: str = "best_effort"
    state: str = "ready"
    linked_event_id: UUID | None = None
    linked_entity_ids: list[UUID] = Field(default_factory=list)
    context_json: dict[str, Any] = Field(default_factory=dict)
    auto_decompose: bool = True
    subtasks: list[IntakeSubtaskCreate] = Field(default_factory=list)


class RuntimeIntakeResponse(BaseModel):
    root_task_id: UUID
    task_ids: list[UUID]
    edge_ids: list[UUID]


class RuntimeTickResponse(BaseModel):
    promoted_schedule_count: int = 0
    planned_dispatch_count: int = 0
    submitted_dispatch_count: int = 0
    reconciled_dispatch_count: int = 0


class EventIntakeResponse(BaseModel):
    created_task_ids: list[UUID]
