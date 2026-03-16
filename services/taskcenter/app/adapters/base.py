from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from ..schemas.events import ObservationEnvelope


DEFAULT_WORKSPACE_ID = UUID("00000000-0000-0000-0000-000000000000")


class BaseAdapter:
    """Base class for component adapters that normalize webhooks into ObservationEnvelopes."""

    source_component: str = "unknown"

    def normalize(
        self,
        payload: dict[str, Any],
        headers: dict[str, Any] | None = None,
    ) -> list[ObservationEnvelope]:
        """Convert a raw webhook payload into one or more observation envelopes."""

        raise NotImplementedError

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _as_list(value: Any) -> list[Any]:
        if isinstance(value, list):
            return value
        if isinstance(value, tuple):
            return list(value)
        if isinstance(value, dict):
            return [value]
        return []

    @staticmethod
    def _stringify(value: Any) -> str | None:
        if value is None:
            return None
        return str(value)

    @staticmethod
    def _clean_dict(values: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in values.items() if value is not None}

    @staticmethod
    def _parse_uuid(value: Any) -> UUID | None:
        if isinstance(value, UUID):
            return value
        if value in (None, ""):
            return None

        try:
            return UUID(str(value))
        except (TypeError, ValueError, AttributeError):
            return None

    @classmethod
    def _coerce_workspace_id(cls, value: Any) -> UUID:
        return cls._parse_uuid(value) or DEFAULT_WORKSPACE_ID

    @classmethod
    def _derive_workspace_id(cls, value: Any) -> UUID:
        parsed = cls._parse_uuid(value)
        if parsed is not None:
            return parsed
        if value in (None, ""):
            return DEFAULT_WORKSPACE_ID

        try:
            return uuid5(NAMESPACE_URL, f"taskcenter:{cls.source_component}:{value}")
        except (TypeError, ValueError, AttributeError):
            return DEFAULT_WORKSPACE_ID

    @staticmethod
    def _parse_datetime(value: Any) -> datetime:
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc)

        if isinstance(value, str) and value:
            normalized = value.replace("Z", "+00:00")
            try:
                parsed = datetime.fromisoformat(normalized)
            except ValueError:
                return datetime.now(timezone.utc)

            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)

        return datetime.now(timezone.utc)

    @staticmethod
    def _header_value(headers: dict[str, Any] | None, name: str) -> str | None:
        if not headers:
            return None

        direct_value = headers.get(name)
        if direct_value is not None:
            return str(direct_value)

        expected_name = name.lower()
        for key, value in headers.items():
            if isinstance(key, str) and key.lower() == expected_name:
                return BaseAdapter._stringify(value)

        return None
