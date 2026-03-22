from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.entities import Entity, EntityAlias
from ..models.tasks import AcceptanceSpec, Task, TaskEntity


class DispatchPayloadBuilder:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def build(self, task: Task) -> dict[str, Any]:
        entities_result = await self.session.execute(
            select(TaskEntity, Entity)
            .join(Entity, Entity.id == TaskEntity.entity_id)
            .where(TaskEntity.task_id == task.id)
            .order_by(TaskEntity.relationship.asc(), Entity.canonical_name.asc())
        )
        entity_pairs = entities_result.all()
        entity_ids = [entity.id for _, entity in entity_pairs]

        aliases_by_entity_id: dict[Any, list[str]] = {}
        if entity_ids:
            aliases_result = await self.session.execute(
                select(EntityAlias)
                .where(EntityAlias.entity_id.in_(entity_ids))
                .order_by(EntityAlias.alias_value.asc())
            )
            for alias in aliases_result.scalars().all():
                aliases_by_entity_id.setdefault(alias.entity_id, []).append(alias.alias_value)

        specs_result = await self.session.execute(
            select(AcceptanceSpec)
            .where(AcceptanceSpec.task_id == task.id)
            .order_by(AcceptanceSpec.ordinal.asc(), AcceptanceSpec.created_at.asc())
        )
        acceptance_specs = [
            {
                "id": str(spec.id),
                "check_type": spec.check_type,
                "check_name": spec.check_name,
                "check_config_json": dict(spec.check_config_json or {}),
                "required": spec.required,
                "ordinal": spec.ordinal,
            }
            for spec in specs_result.scalars().all()
        ]

        linked_entities = [
            {
                "entity_id": str(entity.id),
                "relationship": task_entity.relationship,
                "ontology_type": entity.ontology_type,
                "canonical_name": entity.canonical_name,
                "canonical_summary": entity.canonical_summary,
                "aliases": aliases_by_entity_id.get(entity.id, []),
                "metadata_json": dict(entity.metadata_json or {}),
            }
            for task_entity, entity in entity_pairs
        ]

        return {
            "task_id": str(task.id),
            "workspace_id": str(task.workspace_id),
            "parent_task_id": str(task.parent_task_id) if task.parent_task_id else None,
            "title": task.title,
            "objective": task.objective,
            "summary": task.objective or task.title,
            "task_type": task.task_type,
            "priority": task.priority,
            "risk_level": task.risk_level,
            "success_mode": task.success_mode,
            "approval_policy": task.approval_policy,
            "execution_family": task.assigned_execution_family,
            "context": dict(task.context_json or {}),
            "linked_entities": linked_entities,
            "acceptance_specs": acceptance_specs,
        }
