from __future__ import annotations

from typing import Any

from .base import BaseAdapter
from ..schemas.events import ObservationEnvelope


TASK_RUN_EVENT_TYPES = {
    "task_run.completed",
    "task_run.failed",
    "task_run.cancelled",
}
DISPATCH_EVENT_TYPES = {
    "dispatch.accepted",
    "dispatch.started",
    "dispatch.progress",
    "dispatch.awaiting_approval",
    "dispatch.publish_state",
    "dispatch.completed",
    "dispatch.failed",
    "dispatch.cancelled",
}


class ClawClusterAdapter(BaseAdapter):
    source_component = "clawcluster"

    def normalize(
        self,
        payload: dict[str, Any],
        headers: dict[str, Any] | None = None,
    ) -> list[ObservationEnvelope]:
        payload = self._as_dict(payload)
        event_type = self._stringify(payload.get("event_type"))
        if event_type is None:
            return []

        if event_type in TASK_RUN_EVENT_TYPES:
            envelope = self._normalize_task_run(payload, event_type)
            return [envelope] if envelope is not None else []

        if event_type in DISPATCH_EVENT_TYPES:
            envelope = self._normalize_dispatch(payload, event_type)
            return [envelope] if envelope is not None else []

        if event_type == "artifact.created":
            return self._normalize_artifacts(payload, event_type)

        return []

    def _normalize_task_run(
        self,
        payload: dict[str, Any],
        event_type: str,
    ) -> ObservationEnvelope:
        task_run_id = self._stringify(payload.get("task_run_id"))
        return ObservationEnvelope(
            source_component=self.source_component,
            source_object_type="task_run",
            event_type=event_type,
            workspace_id=self._coerce_workspace_id(payload.get("workspace_id")),
            actor_ref=self._stringify(payload.get("actor_ref")),
            source_native_id=task_run_id,
            display_name=f"Task run {task_run_id}" if task_run_id else "Task run",
            secondary_identifiers_json=self._clean_dict(
                {
                    "work_item_id": payload.get("work_item_id"),
                    "dispatch_id": payload.get("dispatch_id"),
                }
            ),
            deep_link=None,
            payload_json=self._as_dict(payload.get("result")),
            raw_ref=None,
            observed_at=self._parse_datetime(payload.get("timestamp")),
        )

    def _normalize_dispatch(
        self,
        payload: dict[str, Any],
        event_type: str,
    ) -> ObservationEnvelope:
        dispatch_id = self._stringify(payload.get("dispatch_id"))
        return ObservationEnvelope(
            source_component=self.source_component,
            source_object_type="dispatch",
            event_type=event_type,
            workspace_id=self._coerce_workspace_id(payload.get("workspace_id")),
            actor_ref=self._stringify(payload.get("actor_ref")),
            source_native_id=dispatch_id,
            display_name=f"Dispatch {dispatch_id}" if dispatch_id else "Dispatch",
            secondary_identifiers_json=self._clean_dict(
                {
                    "work_item_id": payload.get("work_item_id"),
                    "task_run_id": payload.get("task_run_id"),
                    "status": payload.get("status"),
                }
            ),
            deep_link=None,
            payload_json=self._clean_dict(
                {
                    "result": self._as_dict(payload.get("result")),
                    "artifacts": self._as_list(payload.get("artifacts")),
                    "metadata": self._as_dict(payload.get("metadata")),
                }
            ),
            raw_ref=None,
            observed_at=self._parse_datetime(payload.get("timestamp")),
        )

    def _normalize_artifacts(
        self,
        payload: dict[str, Any],
        event_type: str,
    ) -> list[ObservationEnvelope]:
        secondary_identifiers = self._clean_dict(
            {
                "work_item_id": payload.get("work_item_id"),
                "dispatch_id": payload.get("dispatch_id"),
            }
        )
        observed_at = self._parse_datetime(payload.get("timestamp"))
        workspace_id = self._coerce_workspace_id(payload.get("workspace_id"))
        actor_ref = self._stringify(payload.get("actor_ref"))
        result_payload = self._as_dict(payload.get("result"))

        envelopes: list[ObservationEnvelope] = []
        for artifact in self._as_list(payload.get("artifacts")):
            artifact_dict = self._as_dict(artifact)
            artifact_id = self._stringify(artifact_dict.get("id"))
            display_name = self._stringify(artifact_dict.get("name") or artifact_dict.get("filename") or artifact_id)
            envelopes.append(
                ObservationEnvelope(
                    source_component=self.source_component,
                    source_object_type="artifact",
                    event_type=event_type,
                    workspace_id=workspace_id,
                    actor_ref=actor_ref,
                    source_native_id=artifact_id,
                    display_name=display_name,
                    secondary_identifiers_json=dict(secondary_identifiers),
                    deep_link=None,
                    payload_json=dict(result_payload),
                    raw_ref=None,
                    observed_at=observed_at,
                )
            )

        return envelopes
