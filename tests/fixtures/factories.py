from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dispatches import Dispatch
from app.models.entities import Entity, EntityAlias, EntityObservation
from app.models.tasks import Task, TaskEdge


logger = logging.getLogger("tests.factories")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def create_entity(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    ontology_type: str = "document",
    canonical_name: str | None = None,
    canonical_summary: str | None = None,
    status: str = "active",
    metadata_json: dict[str, Any] | None = None,
) -> Entity:
    entity = Entity(
        workspace_id=workspace_id,
        ontology_type=ontology_type,
        canonical_name=canonical_name or f"entity-{uuid4().hex[:8]}",
        canonical_summary=canonical_summary,
        status=status,
        metadata_json=metadata_json or {},
    )
    session.add(entity)
    await session.flush()
    logger.info(
        "Created entity id=%s workspace_id=%s ontology_type=%s canonical_name=%s",
        entity.id,
        entity.workspace_id,
        entity.ontology_type,
        entity.canonical_name,
    )
    return entity


async def create_alias(
    session: AsyncSession,
    *,
    entity_id: UUID,
    alias_value: str,
    alias_type: str = "display_name",
    source_component: str | None = None,
    is_primary: bool = False,
) -> EntityAlias:
    alias = EntityAlias(
        entity_id=entity_id,
        alias_type=alias_type,
        alias_value=alias_value,
        source_component=source_component,
        is_primary=is_primary,
    )
    session.add(alias)
    await session.flush()
    logger.info(
        "Created alias id=%s entity_id=%s alias_value=%s is_primary=%s",
        alias.id,
        alias.entity_id,
        alias.alias_value,
        alias.is_primary,
    )
    return alias


async def create_observation(
    session: AsyncSession,
    *,
    entity_id: UUID,
    source_component: str,
    source_object_type: str,
    observed_name: str,
    source_native_id: str | None = None,
    locator_json: dict[str, Any] | None = None,
    raw_ref: str | None = None,
) -> EntityObservation:
    observation = EntityObservation(
        entity_id=entity_id,
        source_component=source_component,
        source_object_type=source_object_type,
        source_native_id=source_native_id,
        observed_name=observed_name,
        locator_json=locator_json or {},
        raw_ref=raw_ref,
        observed_at=utcnow(),
        confidence=1.0,
        fingerprint=f"fp-{uuid4().hex}",
    )
    session.add(observation)
    await session.flush()
    logger.info(
        "Created observation id=%s entity_id=%s source_component=%s source_native_id=%s locator=%s",
        observation.id,
        observation.entity_id,
        observation.source_component,
        observation.source_native_id,
        observation.locator_json,
    )
    return observation


async def create_task(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    title: str,
    state: str = "draft",
    priority: int = 0,
    assigned_execution_family: str | None = None,
    approval_policy: str | None = None,
    context_json: dict[str, Any] | None = None,
    parent_task_id: UUID | None = None,
) -> Task:
    task = Task(
        workspace_id=workspace_id,
        parent_task_id=parent_task_id,
        title=title,
        state=state,
        priority=priority,
        assigned_execution_family=assigned_execution_family,
        approval_policy=approval_policy,
        context_json=context_json or {},
    )
    session.add(task)
    await session.flush()
    logger.info(
        "Created task id=%s title=%s state=%s priority=%s execution_family=%s approval_policy=%s",
        task.id,
        task.title,
        task.state,
        task.priority,
        task.assigned_execution_family,
        task.approval_policy,
    )
    return task


async def create_task_edge(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    source_task_id: UUID,
    target_task_id: UUID,
    edge_kind: str = "depends_on",
    metadata_json: dict[str, Any] | None = None,
) -> TaskEdge:
    edge = TaskEdge(
        workspace_id=workspace_id,
        source_task_id=source_task_id,
        target_task_id=target_task_id,
        edge_kind=edge_kind,
        metadata_json=metadata_json or {},
    )
    session.add(edge)
    await session.flush()
    logger.info(
        "Created task edge id=%s source_task_id=%s target_task_id=%s edge_kind=%s",
        edge.id,
        edge.source_task_id,
        edge.target_task_id,
        edge.edge_kind,
    )
    return edge


async def create_dispatch(
    session: AsyncSession,
    *,
    task_id: UUID,
    workspace_id: UUID,
    target: str,
    execution_family: str | None = None,
    payload_json: dict[str, Any] | None = None,
    state: str = "pending",
) -> Dispatch:
    dispatch = Dispatch(
        task_id=task_id,
        workspace_id=workspace_id,
        target=target,
        execution_family=execution_family,
        payload_json=payload_json or {},
        state=state,
    )
    session.add(dispatch)
    await session.flush()
    logger.info(
        "Created dispatch id=%s task_id=%s target=%s state=%s",
        dispatch.id,
        dispatch.task_id,
        dispatch.target,
        dispatch.state,
    )
    return dispatch
