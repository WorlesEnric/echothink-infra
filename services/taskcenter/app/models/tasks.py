from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from .common import ACCEPTANCE_CHECK_TYPE_ENUM, SUCCESS_MODE_ENUM, TASKCENTER_SCHEMA, TASK_EDGE_KIND_ENUM, TASK_STATE_ENUM


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = {"schema": TASKCENTER_SCHEMA}

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    parent_task_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey(f"{TASKCENTER_SCHEMA}.tasks.id"))
    title: Mapped[str] = mapped_column(Text, nullable=False)
    objective: Mapped[str | None] = mapped_column(Text)
    task_type: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(TASK_STATE_ENUM, nullable=False, server_default=text("'draft'"))
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    risk_level: Mapped[str | None] = mapped_column(Text)
    requested_by_actor_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey(f"{TASKCENTER_SCHEMA}.actors.id"))
    assigned_to_actor_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey(f"{TASKCENTER_SCHEMA}.actors.id"))
    assigned_execution_family: Mapped[str | None] = mapped_column(Text)
    success_mode: Mapped[str] = mapped_column(SUCCESS_MODE_ENUM, nullable=False, server_default=text("'best_effort'"))
    approval_policy: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    schedule_policy_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    context_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class TaskEntity(Base):
    __tablename__ = "task_entities"
    __table_args__ = (
        UniqueConstraint("task_id", "entity_id", name="task_entities_task_id_entity_id_key"),
        {"schema": TASKCENTER_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    task_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    relationship: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'related'"))


class TaskEdge(Base):
    __tablename__ = "task_edges"
    __table_args__ = (
        UniqueConstraint(
            "source_task_id",
            "target_task_id",
            "edge_kind",
            name="task_edges_source_task_id_target_task_id_edge_kind_key",
        ),
        {"schema": TASKCENTER_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    source_task_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_task_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    edge_kind: Mapped[str] = mapped_column(TASK_EDGE_KIND_ENUM, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class TaskMessage(Base):
    __tablename__ = "task_messages"
    __table_args__ = {"schema": TASKCENTER_SCHEMA}

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    task_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey(f"{TASKCENTER_SCHEMA}.actors.id"))
    message_type: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AcceptanceSpec(Base):
    __tablename__ = "acceptance_specs"
    __table_args__ = {"schema": TASKCENTER_SCHEMA}

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    task_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    check_type: Mapped[str] = mapped_column(ACCEPTANCE_CHECK_TYPE_ENUM, nullable=False)
    check_name: Mapped[str] = mapped_column(Text, nullable=False)
    check_config_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AcceptanceResult(Base):
    __tablename__ = "acceptance_results"
    __table_args__ = {"schema": TASKCENTER_SCHEMA}

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    spec_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.acceptance_specs.id", ondelete="CASCADE"),
        nullable=False,
    )
    task_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    passed: Mapped[bool | None] = mapped_column(Boolean)
    result_data_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    evaluated_by_actor_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey(f"{TASKCENTER_SCHEMA}.actors.id"))
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
