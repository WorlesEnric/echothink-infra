from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.common import TASKCENTER_SCHEMA
from ..models.entities import Entity, EntityAlias, EntityObservation


@dataclass(slots=True)
class _FuzzyCandidate:
    entity: Entity
    score: float


class EntityResolver:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def resolve(
        self,
        workspace_id: UUID,
        source_component: str,
        source_object_type: str,
        source_native_id: str | None,
        display_name: str,
        secondary_identifiers: dict[str, Any],
        ontology_type: str | None = None,
    ) -> tuple[Entity, bool]:
        """Returns ``(entity, is_new)`` for the supplied observation."""

        resolved_display_name = display_name.strip() or (source_native_id or "").strip() or source_object_type.strip()

        if source_native_id:
            entity = await self._match_by_native_id(
                workspace_id=workspace_id,
                source_component=source_component,
                source_native_id=source_native_id,
                ontology_type=ontology_type,
            )
            if entity is not None:
                return entity, False

        if secondary_identifiers:
            entity = await self._match_by_compound_id(
                workspace_id=workspace_id,
                secondary_identifiers=secondary_identifiers,
                ontology_type=ontology_type,
            )
            if entity is not None:
                return entity, False

        entity = await self._match_by_alias(
            workspace_id=workspace_id,
            display_name=resolved_display_name,
            ontology_type=ontology_type,
        )
        if entity is not None:
            return entity, False

        candidates = await self._fuzzy_search(
            workspace_id=workspace_id,
            display_name=resolved_display_name,
            ontology_type=ontology_type,
        )
        if candidates:
            best_candidate = candidates[0]
            high_confidence = [candidate for candidate in candidates if candidate.score > 0.7]
            medium_confidence = [candidate for candidate in candidates if 0.3 <= candidate.score <= 0.7]

            if not high_confidence and len(medium_confidence) > 1:
                setattr(best_candidate.entity, "needs_confirmation", True)

            return best_candidate.entity, False

        entity = await self._create_entity(
            workspace_id=workspace_id,
            display_name=resolved_display_name,
            source_object_type=source_object_type,
            ontology_type=ontology_type,
        )
        return entity, True

    async def _match_by_native_id(
        self,
        workspace_id: UUID,
        source_component: str,
        source_native_id: str,
        ontology_type: str | None = None,
    ) -> Entity | None:
        statement = (
            select(Entity)
            .join(EntityObservation, EntityObservation.entity_id == Entity.id)
            .where(
                Entity.workspace_id == workspace_id,
                EntityObservation.source_component == source_component,
                EntityObservation.source_native_id == source_native_id,
            )
            .order_by(EntityObservation.observed_at.desc())
            .limit(1)
        )
        if ontology_type:
            statement = statement.where(Entity.ontology_type == ontology_type)

        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def _match_by_compound_id(
        self,
        workspace_id: UUID,
        secondary_identifiers: dict[str, Any],
        ontology_type: str | None = None,
    ) -> Entity | None:
        lookup_payloads = self._build_compound_lookup_payloads(secondary_identifiers)
        if not lookup_payloads:
            return None

        for lookup_payload in lookup_payloads:
            statement = (
                select(Entity)
                .join(EntityObservation, EntityObservation.entity_id == Entity.id)
                .where(
                    Entity.workspace_id == workspace_id,
                    EntityObservation.locator_json.contains(lookup_payload),
                )
                .order_by(EntityObservation.observed_at.desc())
                .limit(1)
            )
            if ontology_type:
                statement = statement.where(Entity.ontology_type == ontology_type)

            result = await self.session.execute(statement)
            entity = result.scalar_one_or_none()
            if entity is not None:
                return entity

        return None

    async def _match_by_alias(
        self,
        workspace_id: UUID,
        display_name: str,
        ontology_type: str | None = None,
    ) -> Entity | None:
        normalized_display_name = self._normalize_name(display_name)
        if not normalized_display_name:
            return None

        statement = (
            select(Entity)
            .join(EntityAlias, EntityAlias.entity_id == Entity.id)
            .where(
                Entity.workspace_id == workspace_id,
                EntityAlias.alias_value == normalized_display_name,
            )
            .order_by(EntityAlias.is_primary.desc(), Entity.created_at.asc())
            .limit(1)
        )
        if ontology_type:
            statement = statement.where(Entity.ontology_type == ontology_type)

        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def _fuzzy_search(
        self,
        workspace_id: UUID,
        display_name: str,
        ontology_type: str | None = None,
    ) -> list[_FuzzyCandidate]:
        normalized_display_name = self._normalize_name(display_name)
        if not normalized_display_name:
            return []

        ontology_clause = ""
        if ontology_type:
            ontology_clause = " AND e.ontology_type = :ontology_type"

        alias_sql = text(
            f"""
            SELECT e.id AS entity_id, similarity(ea.alias_value, :query) AS sim
            FROM {TASKCENTER_SCHEMA}.entities AS e
            JOIN {TASKCENTER_SCHEMA}.entity_aliases AS ea ON ea.entity_id = e.id
            WHERE e.workspace_id = :workspace_id
              {ontology_clause}
              AND similarity(ea.alias_value, :query) > 0.3
            ORDER BY sim DESC
            LIMIT 5
            """
        )
        observation_sql = text(
            f"""
            SELECT e.id AS entity_id, similarity(lower(eo.observed_name), :query) AS sim
            FROM {TASKCENTER_SCHEMA}.entities AS e
            JOIN {TASKCENTER_SCHEMA}.entity_observations AS eo ON eo.entity_id = e.id
            WHERE e.workspace_id = :workspace_id
              {ontology_clause}
              AND similarity(lower(eo.observed_name), :query) > 0.3
            ORDER BY sim DESC
            LIMIT 5
            """
        )

        params: dict[str, Any] = {
            "workspace_id": workspace_id,
            "query": normalized_display_name,
        }
        if ontology_type:
            params["ontology_type"] = ontology_type

        alias_rows = (await self.session.execute(alias_sql, params)).mappings().all()
        observation_rows = (await self.session.execute(observation_sql, params)).mappings().all()

        scores_by_entity_id: dict[UUID, float] = {}
        for row in [*alias_rows, *observation_rows]:
            entity_id = row["entity_id"]
            if isinstance(entity_id, str):
                entity_id = UUID(entity_id)

            score = float(row["sim"])
            existing_score = scores_by_entity_id.get(entity_id, 0.0)
            if score > existing_score:
                scores_by_entity_id[entity_id] = score

        if not scores_by_entity_id:
            return []

        entity_ids = list(scores_by_entity_id)
        entity_result = await self.session.execute(select(Entity).where(Entity.id.in_(entity_ids)))
        entities_by_id = {entity.id: entity for entity in entity_result.scalars().all()}

        candidates = [
            _FuzzyCandidate(entity=entities_by_id[entity_id], score=score)
            for entity_id, score in scores_by_entity_id.items()
            if entity_id in entities_by_id
        ]
        return sorted(candidates, key=lambda candidate: (-candidate.score, candidate.entity.canonical_name.lower()))

    async def _create_entity(
        self,
        workspace_id: UUID,
        display_name: str,
        source_object_type: str,
        ontology_type: str | None = None,
    ) -> Entity:
        entity = Entity(
            workspace_id=workspace_id,
            ontology_type=ontology_type or self._infer_ontology_type(source_object_type),
            canonical_name=display_name,
        )
        self.session.add(entity)
        await self.session.flush()
        return entity

    def _infer_ontology_type(self, source_object_type: str) -> str:
        normalized_source_object_type = source_object_type.strip().lower()
        direct_matches = {
            "document",
            "workflow",
            "issue",
            "merge_request",
            "task",
            "task_run",
            "approval",
            "artifact",
        }
        if normalized_source_object_type in direct_matches:
            return normalized_source_object_type

        mapping = {
            "table": "database_table",
            "schema": "database_schema",
        }
        return mapping.get(normalized_source_object_type, "artifact")

    @staticmethod
    def _normalize_name(value: str) -> str:
        return value.strip().lower()

    @staticmethod
    def _build_compound_lookup_payloads(secondary_identifiers: dict[str, Any]) -> list[dict[str, Any]]:
        lookup_payloads: list[dict[str, Any]] = []
        preferred_key_sets = (
            ("project", "iid"),
            ("schema", "table"),
        )

        for key_set in preferred_key_sets:
            if all(EntityResolver._has_identifier_value(secondary_identifiers.get(key)) for key in key_set):
                lookup_payloads.append({key: secondary_identifiers[key] for key in key_set})

        compact_identifiers = {
            key: value
            for key, value in secondary_identifiers.items()
            if EntityResolver._has_identifier_value(value)
        }
        if len(compact_identifiers) >= 2 and compact_identifiers not in lookup_payloads:
            lookup_payloads.append(compact_identifiers)

        return lookup_payloads

    @staticmethod
    def _has_identifier_value(value: Any) -> bool:
        if value is None:
            return False
        if isinstance(value, str):
            return bool(value.strip())
        return True
