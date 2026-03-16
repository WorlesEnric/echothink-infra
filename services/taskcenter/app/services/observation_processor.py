from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.entities import Entity, EntityAlias, EntityObservation
from ..models.events import Event, EventEntity
from ..schemas.events import ObservationEnvelope
from .entity_resolver import EntityResolver


class ObservationProcessor:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def process(self, envelope: ObservationEnvelope) -> tuple[Event, Entity]:
        """Process an observation envelope and return ``(event, resolved_entity)``."""

        display_name = self._resolve_display_name(envelope)
        payload_json = dict(envelope.payload_json)
        if envelope.secondary_identifiers_json:
            payload_json["secondary_identifiers"] = dict(envelope.secondary_identifiers_json)

        try:
            event = Event(
                workspace_id=envelope.workspace_id,
                source_component=envelope.source_component,
                source_object_type=envelope.source_object_type,
                event_type=envelope.event_type,
                actor_ref=envelope.actor_ref,
                source_native_id=envelope.source_native_id,
                display_name=envelope.display_name,
                deep_link=envelope.deep_link,
                payload_json=payload_json,
                raw_ref=envelope.raw_ref,
                observed_at=envelope.observed_at,
            )
            self.session.add(event)
            await self.session.flush()

            resolver = EntityResolver(self.session)
            entity, is_new = await resolver.resolve(
                workspace_id=envelope.workspace_id,
                source_component=envelope.source_component,
                source_object_type=envelope.source_object_type,
                source_native_id=envelope.source_native_id,
                display_name=display_name,
                secondary_identifiers=dict(envelope.secondary_identifiers_json),
            )

            await self._upsert_observation(envelope=envelope, entity=entity, display_name=display_name)
            if envelope.display_name and envelope.display_name.strip():
                await self._ensure_alias(
                    entity=entity,
                    display_name=envelope.display_name,
                    source_component=envelope.source_component,
                    is_new=is_new,
                )

            self.session.add(EventEntity(event_id=event.id, entity_id=entity.id, role="related"))
            await self.session.commit()
            return event, entity
        except Exception:
            await self.session.rollback()
            raise

    async def _upsert_observation(
        self,
        envelope: ObservationEnvelope,
        entity: Entity,
        display_name: str,
    ) -> EntityObservation:
        observation = await self._find_existing_observation(envelope)
        if observation is None:
            observation = EntityObservation(
                entity_id=entity.id,
                source_component=envelope.source_component,
                source_object_type=envelope.source_object_type,
                source_native_id=envelope.source_native_id,
                observed_name=display_name,
                locator_json=dict(envelope.secondary_identifiers_json),
                raw_ref=envelope.raw_ref,
                observed_at=envelope.observed_at,
                confidence=1.0,
                fingerprint=self._build_fingerprint(envelope=envelope, display_name=display_name),
            )
            self.session.add(observation)
            await self.session.flush()
            return observation

        observation.entity_id = entity.id
        observation.source_component = envelope.source_component
        observation.source_object_type = envelope.source_object_type
        observation.source_native_id = envelope.source_native_id
        observation.observed_name = display_name
        observation.locator_json = dict(envelope.secondary_identifiers_json)
        observation.raw_ref = envelope.raw_ref
        observation.observed_at = envelope.observed_at
        observation.confidence = 1.0
        observation.fingerprint = self._build_fingerprint(envelope=envelope, display_name=display_name)
        await self.session.flush()
        return observation

    async def _ensure_alias(
        self,
        entity: Entity,
        display_name: str,
        source_component: str,
        is_new: bool,
    ) -> EntityAlias:
        normalized_display_name = display_name.strip().lower()
        result = await self.session.execute(
            select(EntityAlias)
            .where(
                EntityAlias.entity_id == entity.id,
                EntityAlias.alias_value == normalized_display_name,
            )
            .limit(1)
        )
        alias = result.scalar_one_or_none()
        if alias is not None:
            return alias

        alias = EntityAlias(
            entity_id=entity.id,
            alias_type="display_name",
            alias_value=normalized_display_name,
            source_component=source_component,
            is_primary=is_new,
        )
        self.session.add(alias)
        await self.session.flush()
        return alias

    async def _find_existing_observation(self, envelope: ObservationEnvelope) -> EntityObservation | None:
        if envelope.source_native_id:
            result = await self.session.execute(
                select(EntityObservation)
                .join(Entity, EntityObservation.entity_id == Entity.id)
                .where(
                    Entity.workspace_id == envelope.workspace_id,
                    EntityObservation.source_component == envelope.source_component,
                    EntityObservation.source_object_type == envelope.source_object_type,
                    EntityObservation.source_native_id == envelope.source_native_id,
                )
                .order_by(EntityObservation.observed_at.desc())
                .limit(1)
            )
            observation = result.scalar_one_or_none()
            if observation is not None:
                return observation

        if envelope.secondary_identifiers_json:
            result = await self.session.execute(
                select(EntityObservation)
                .join(Entity, EntityObservation.entity_id == Entity.id)
                .where(
                    Entity.workspace_id == envelope.workspace_id,
                    EntityObservation.source_component == envelope.source_component,
                    EntityObservation.source_object_type == envelope.source_object_type,
                    EntityObservation.locator_json.contains(dict(envelope.secondary_identifiers_json)),
                )
                .order_by(EntityObservation.observed_at.desc())
                .limit(1)
            )
            observation = result.scalar_one_or_none()
            if observation is not None:
                return observation

        return None

    @staticmethod
    def _resolve_display_name(envelope: ObservationEnvelope) -> str:
        if envelope.display_name and envelope.display_name.strip():
            return envelope.display_name.strip()
        if envelope.source_native_id and envelope.source_native_id.strip():
            return envelope.source_native_id.strip()
        return envelope.source_object_type.strip()

    @staticmethod
    def _build_fingerprint(envelope: ObservationEnvelope, display_name: str) -> str:
        payload = {
            "workspace_id": str(envelope.workspace_id),
            "source_component": envelope.source_component,
            "source_object_type": envelope.source_object_type,
            "source_native_id": envelope.source_native_id,
            "display_name": display_name,
            "secondary_identifiers": envelope.secondary_identifiers_json,
        }
        serialized = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
