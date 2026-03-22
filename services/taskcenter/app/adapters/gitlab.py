from __future__ import annotations

from typing import Any
from uuid import UUID

from .base import BaseAdapter
from ..schemas.events import ObservationEnvelope


class GitLabAdapter(BaseAdapter):
    source_component = "gitlab"

    def _project_workspace_id(self, project: dict[str, Any]) -> UUID:
        namespace_id = self._stringify(project.get("namespace_id"))
        if namespace_id is not None:
            return self._derive_workspace_id(namespace_id)

        path_with_namespace = self._stringify(project.get("path_with_namespace"))
        if path_with_namespace is not None and "/" in path_with_namespace:
            return self._derive_workspace_id(path_with_namespace.rsplit("/", 1)[0])

        return self._derive_workspace_id(project.get("namespace"))

    def normalize(
        self,
        payload: dict[str, Any],
        headers: dict[str, Any] | None = None,
    ) -> list[ObservationEnvelope]:
        payload = self._as_dict(payload)
        object_kind = (self._stringify(payload.get("object_kind")) or "").lower()
        gitlab_event = (self._header_value(headers, "X-Gitlab-Event") or "").lower()

        if object_kind == "issue" or gitlab_event == "issue hook":
            envelope = self._normalize_issue(payload)
        elif object_kind == "merge_request" or gitlab_event == "merge request hook":
            envelope = self._normalize_merge_request(payload)
        elif object_kind == "push" or gitlab_event == "push hook":
            envelope = self._normalize_push(payload)
        elif object_kind == "pipeline" or gitlab_event == "pipeline hook":
            envelope = self._normalize_pipeline(payload)
        else:
            return []

        if envelope is None:
            return []
        return [envelope]

    def _normalize_issue(self, payload: dict[str, Any]) -> ObservationEnvelope | None:
        project = self._as_dict(payload.get("project"))
        attributes = self._as_dict(payload.get("object_attributes"))
        user = self._as_dict(payload.get("user"))
        event_type = self._stringify(attributes.get("action"))
        if event_type is None:
            return None

        return ObservationEnvelope(
            source_component=self.source_component,
            source_object_type="issue",
            event_type=event_type,
            workspace_id=self._project_workspace_id(project),
            actor_ref=self._stringify(user.get("username")),
            source_native_id=self._stringify(attributes.get("id")),
            display_name=self._stringify(attributes.get("title")),
            secondary_identifiers_json=self._clean_dict(
                {
                    "project_id": project.get("id"),
                    "iid": attributes.get("iid"),
                    "project_path": project.get("path_with_namespace"),
                }
            ),
            deep_link=self._stringify(attributes.get("url")),
            payload_json=dict(payload),
            raw_ref=None,
            observed_at=self._parse_datetime(
                attributes.get("updated_at") or attributes.get("created_at") or payload.get("event_created_at")
            ),
        )

    def _normalize_merge_request(self, payload: dict[str, Any]) -> ObservationEnvelope | None:
        project = self._as_dict(payload.get("project"))
        attributes = self._as_dict(payload.get("object_attributes"))
        user = self._as_dict(payload.get("user"))
        event_type = self._stringify(attributes.get("action"))
        if event_type is None:
            return None

        return ObservationEnvelope(
            source_component=self.source_component,
            source_object_type="merge_request",
            event_type=event_type,
            workspace_id=self._project_workspace_id(project),
            actor_ref=self._stringify(user.get("username")),
            source_native_id=self._stringify(attributes.get("id")),
            display_name=self._stringify(attributes.get("title")),
            secondary_identifiers_json=self._clean_dict(
                {
                    "project_id": project.get("id"),
                    "iid": attributes.get("iid"),
                    "project_path": project.get("path_with_namespace"),
                    "source_branch": attributes.get("source_branch"),
                    "target_branch": attributes.get("target_branch"),
                }
            ),
            deep_link=self._stringify(attributes.get("url")),
            payload_json=dict(payload),
            raw_ref=None,
            observed_at=self._parse_datetime(
                attributes.get("updated_at") or attributes.get("created_at") or payload.get("event_created_at")
            ),
        )

    def _normalize_push(self, payload: dict[str, Any]) -> ObservationEnvelope:
        project = self._as_dict(payload.get("project"))
        user = self._as_dict(payload.get("user"))
        commits = self._as_list(payload.get("commits"))
        last_commit = commits[-1] if commits and isinstance(commits[-1], dict) else {}

        return ObservationEnvelope(
            source_component=self.source_component,
            source_object_type="repository",
            event_type="push",
            workspace_id=self._project_workspace_id(project),
            actor_ref=self._stringify(payload.get("user_username") or user.get("username")),
            source_native_id=self._stringify(project.get("id")),
            display_name=self._stringify(project.get("path_with_namespace")),
            secondary_identifiers_json=self._clean_dict(
                {
                    "ref": payload.get("ref"),
                    "commits_count": payload.get("total_commits_count"),
                }
            ),
            deep_link=self._stringify(project.get("web_url")),
            payload_json=dict(payload),
            raw_ref=None,
            observed_at=self._parse_datetime(payload.get("event_created_at") or last_commit.get("timestamp")),
        )

    def _normalize_pipeline(self, payload: dict[str, Any]) -> ObservationEnvelope | None:
        project = self._as_dict(payload.get("project"))
        attributes = self._as_dict(payload.get("object_attributes"))
        user = self._as_dict(payload.get("user"))
        event_type = self._stringify(attributes.get("status"))
        if event_type is None:
            return None

        pipeline_id = self._stringify(attributes.get("id"))
        return ObservationEnvelope(
            source_component=self.source_component,
            source_object_type="pipeline",
            event_type=event_type,
            workspace_id=self._project_workspace_id(project),
            actor_ref=self._stringify(user.get("username")),
            source_native_id=pipeline_id,
            display_name=self._stringify(attributes.get("ref") or project.get("path_with_namespace") or pipeline_id),
            secondary_identifiers_json=self._clean_dict(
                {
                    "project_id": project.get("id"),
                    "project_path": project.get("path_with_namespace"),
                    "ref": attributes.get("ref"),
                    "sha": attributes.get("sha"),
                }
            ),
            deep_link=self._stringify(attributes.get("url") or project.get("web_url")),
            payload_json=dict(payload),
            raw_ref=None,
            observed_at=self._parse_datetime(
                attributes.get("updated_at") or attributes.get("created_at") or payload.get("event_created_at")
            ),
        )
