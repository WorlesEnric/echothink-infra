from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DispatchCreate(BaseModel):
    task_id: UUID
    workspace_id: UUID
    target: str
    execution_family: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)
    state: str = "pending"


class DispatchUpdate(BaseModel):
    state: str | None = None
    execution_family: str | None = None
    payload_json: dict[str, Any] | None = None


class DispatchResponse(BaseModel):
    id: UUID
    task_id: UUID
    workspace_id: UUID
    target: str
    execution_family: str | None = None
    payload_json: dict[str, Any]
    state: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DispatchAttemptCreate(BaseModel):
    attempt_number: int = 1
    status: str
    response_json: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_message: str | None = None


class DispatchAttemptResponse(BaseModel):
    id: UUID
    dispatch_id: UUID
    attempt_number: int
    status: str
    response_json: dict[str, Any]
    started_at: datetime
    completed_at: datetime | None = None
    error_message: str | None = None

    model_config = ConfigDict(from_attributes=True)


class DispatchDetailResponse(BaseModel):
    dispatch: DispatchResponse
    attempts: list[DispatchAttemptResponse]


class ScheduleCreate(BaseModel):
    task_id: UUID | None = None
    workspace_id: UUID
    schedule_type: str
    cron_expression: str | None = None
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    enabled: bool = True
    config_json: dict[str, Any] = Field(default_factory=dict)


class ScheduleUpdate(BaseModel):
    task_id: UUID | None = None
    schedule_type: str | None = None
    cron_expression: str | None = None
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    enabled: bool | None = None
    config_json: dict[str, Any] | None = None


class ScheduleResponse(BaseModel):
    id: UUID
    task_id: UUID | None = None
    workspace_id: UUID
    schedule_type: str
    cron_expression: str | None = None
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    enabled: bool
    config_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
