from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from .common import ENTITY_EDGE_KIND_ENUM, ONTOLOGY_TYPE_ENUM, TASKCENTER_SCHEMA


class Entity(Base):
    __tablename__ = "entities"
    __table_args__ = {"schema": TASKCENTER_SCHEMA}

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    ontology_type: Mapped[str] = mapped_column(ONTOLOGY_TYPE_ENUM, nullable=False)
    canonical_name: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class EntityAlias(Base):
    __tablename__ = "entity_aliases"
    __table_args__ = {"schema": TASKCENTER_SCHEMA}

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    entity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    alias_type: Mapped[str] = mapped_column(Text, nullable=False)
    alias_value: Mapped[str] = mapped_column(Text, nullable=False)
    source_component: Mapped[str | None] = mapped_column(Text)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class EntityObservation(Base):
    __tablename__ = "entity_observations"
    __table_args__ = {"schema": TASKCENTER_SCHEMA}

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    entity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_component: Mapped[str] = mapped_column(Text, nullable=False)
    source_object_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_native_id: Mapped[str | None] = mapped_column(Text)
    observed_name: Mapped[str] = mapped_column(Text, nullable=False)
    locator_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    raw_ref: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0, server_default=text("1.0"))
    fingerprint: Mapped[str | None] = mapped_column(Text)


class EntityEdge(Base):
    __tablename__ = "entity_edges"
    __table_args__ = {"schema": TASKCENTER_SCHEMA}

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    source_entity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_entity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{TASKCENTER_SCHEMA}.entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    edge_kind: Mapped[str] = mapped_column(ENTITY_EDGE_KIND_ENUM, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    valid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    invalid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
