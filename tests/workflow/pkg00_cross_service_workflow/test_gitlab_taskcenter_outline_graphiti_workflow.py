import logging
from uuid import uuid4

import pytest

from tests.component.pkg11_taskcenter_component.test_taskcenter_gitlab_webhook_live_blackbox import (
    _create_gitlab_group_and_project,
    _create_gitlab_project_hook,
    _delete_gitlab_project_and_group,
    _enable_gitlab_local_webhooks,
    _gitlab_api_request,
    _gitlab_root_pat,
    _wait_for_matching_event,
    _wait_for_matching_task,
)
from tests.component.pkg11_taskcenter_component.test_taskcenter_graphiti_runtime_live_blackbox import (
    _wait_for_projected_graphiti_materialization,
)
from tests.component.pkg11_taskcenter_component.test_taskcenter_live_blackbox import (
    _wait_for_outline_document_count,
    _wait_for_task_state,
)
from tests.fixtures.blackbox import _taskcenter_live_runtime_context


logger = logging.getLogger("tests.workflow.gitlab_taskcenter_outline_graphiti")
pytestmark = [pytest.mark.workflow, pytest.mark.e2e, pytest.mark.blackbox, pytest.mark.infra]


@pytest.fixture
def taskcenter_live_workflow_runtime(
    blackbox_stack,
    hatchet_live_auth,
    outline_authenticated_context,
    taskcenter_test_image,
):
    del taskcenter_test_image
    with _taskcenter_live_runtime_context(
        blackbox_stack=blackbox_stack,
        hatchet_live_auth=hatchet_live_auth,
        outline_authenticated_context=outline_authenticated_context,
        env_overrides={
            "AUTO_INTAKE_ENABLED": "true",
            "AUTO_PROJECT_GRAPHITI": "true",
            "RUNTIME_ENABLED": "true",
            "RUNTIME_POLL_INTERVAL_SECONDS": "0.5",
        },
    ) as runtime:
        yield runtime


def _graphiti_base_url(taskcenter_live_workflow_runtime) -> str:
    port = taskcenter_live_workflow_runtime.stack.published_port(
        "echothink-graphiti-server-1",
        8000,
    )
    return f"http://127.0.0.1:{port}"


def test_workflow_real_gitlab_issue_can_flow_through_taskcenter_into_outline_and_graphiti(
    blackbox_stack,
    taskcenter_live_workflow_runtime,
    outline_authenticated_context,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        group_id = None
        project_id = None
        outline_document_id: str | None = None
        projected_entity_id: str | None = None
        group_path = f"bbx-flow-group-{uuid4().hex[:8]}"
        project_path = f"bbx-flow-proj-{uuid4().hex[:8]}"
        issue_title = f"Workflow issue {uuid4().hex[:8]}"

        logger.info(
            "Starting cross-service workflow probe group_path=%s project_path=%s issue_title=%s",
            group_path,
            project_path,
            issue_title,
        )
        _enable_gitlab_local_webhooks(blackbox_stack, token=token)
        group_id, project_id, workspace_id, project_payload = _create_gitlab_group_and_project(
            blackbox_stack,
            token=token,
            group_path=group_path,
            project_path=project_path,
        )

        try:
            hook_payload = _create_gitlab_project_hook(
                blackbox_stack,
                token=token,
                project_id=project_id,
                taskcenter_live_auto_intake_runtime=taskcenter_live_workflow_runtime,
                issues_events=True,
            )
            logger.info("Created GitLab -> Task Center workflow hook payload=%s", hook_payload)
            assert hook_payload["issues_events"] is True

            create_issue_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/issues",
                token=token,
                data={
                    "title": issue_title,
                    "description": "Cross-service live workflow coverage from GitLab into Task Center.",
                },
            )
            assert create_issue_response.status_code == 201
            issue_payload = create_issue_response.json()
            gitlab_issue_id = str(issue_payload["id"])
            logger.info(
                "Created GitLab issue project_id=%s issue_id=%s iid=%s title=%s",
                project_id,
                gitlab_issue_id,
                issue_payload["iid"],
                issue_payload["title"],
            )

            gitlab_event = _wait_for_matching_event(
                taskcenter_live_workflow_runtime,
                workspace_id=workspace_id,
                source_native_id=gitlab_issue_id,
            )
            gitlab_task = _wait_for_matching_task(
                taskcenter_live_workflow_runtime,
                workspace_id=workspace_id,
                source_native_id=gitlab_issue_id,
                timeout_seconds=60.0,
            )
            logger.info(
                "GitLab event/task reached Task Center event=%s task=%s",
                gitlab_event,
                gitlab_task,
            )
            assert gitlab_event["source_component"] == "gitlab"
            assert gitlab_event["source_object_type"] == "issue"
            assert gitlab_task["task_type"].startswith("gitlab.issue.")
            assert gitlab_task["assigned_execution_family"] == "planner"

            document_title = f"Workflow Outline {uuid4().hex[:10]}"
            document_text = (
                f"GitLab issue {issue_title} from project {project_payload['path_with_namespace']} "
                f"was ingested by Task Center and then published into Outline via live Hatchet execution. "
                f"Source issue id {gitlab_issue_id}."
            )
            intake_response = taskcenter_live_workflow_runtime.request(
                "POST",
                "/api/v1/runtime/intake",
                json_body={
                    "workspace_id": workspace_id,
                    "title": f"Create workflow summary document {document_title}",
                    "objective": "Publish a live Outline summary for the GitLab issue that was auto-ingested.",
                    "task_type": "outline.document.create",
                    "context_json": {
                        "collection_id": outline_authenticated_context.collection_id,
                        "title": document_title,
                        "text": document_text,
                        "publish": True,
                    },
                },
            )
            assert intake_response.status_code == 201
            intake_payload = intake_response.json()
            outline_root_task_id = intake_payload["root_task_id"]
            logger.info(
                "Created Task Center runtime intake for Outline publishing root_task_id=%s payload=%s",
                outline_root_task_id,
                intake_payload,
            )

            tick_response = taskcenter_live_workflow_runtime.request(
                "POST",
                f"/api/v1/runtime/tick?workspace_id={workspace_id}",
            )
            assert tick_response.status_code == 200
            tick_payload = tick_response.json()
            logger.info("Workflow runtime tick payload=%s", tick_payload)
            assert tick_payload["planned_dispatch_count"] >= 1
            assert tick_payload["submitted_dispatch_count"] >= 1

            succeeded_task_payload = _wait_for_task_state(
                taskcenter_live_workflow_runtime,
                task_id=outline_root_task_id,
                expected_state="succeeded",
                timeout_seconds=120.0,
            )
            logger.info("Outline runtime intake completed payload=%s", succeeded_task_payload)

            outline_documents = _wait_for_outline_document_count(
                outline_authenticated_context,
                title=document_title,
                expected_count=1,
                timeout_seconds=120.0,
            )
            outline_document_id = outline_documents[0]["id"]
            document_info_response = outline_authenticated_context.api_request(
                "documents.info",
                {"id": outline_document_id},
            )
            assert document_info_response.status_code == 200
            document_info_payload = document_info_response.json()["data"]
            logger.info(
                "Outline document materialized document_id=%s info=%s",
                outline_document_id,
                document_info_payload,
            )
            assert document_info_payload["title"] == document_title
            assert issue_title in document_info_payload["text"]
            assert gitlab_issue_id in document_info_payload["text"]

            outline_event_response = taskcenter_live_workflow_runtime.request(
                "POST",
                "/api/v1/events/ingest",
                json_body={
                    "source_component": "outline",
                    "source_object_type": "document",
                    "event_type": "update",
                    "workspace_id": workspace_id,
                    "actor_ref": "workflow-blackbox",
                    "source_native_id": outline_document_id,
                    "display_name": document_title,
                    "deep_link": f"https://outline.local/doc/{outline_document_id}",
                    "payload_json": {
                        "title": document_title,
                        "summary": document_text,
                        "source_gitlab_issue_title": issue_title,
                        "source_gitlab_issue_id": gitlab_issue_id,
                        "project_path": project_payload["path_with_namespace"],
                    },
                    "observed_at": "2026-03-21T04:00:00Z",
                },
            )
            assert outline_event_response.status_code == 201
            outline_event_id = outline_event_response.json()["id"]
            logger.info(
                "Ingested Outline event back into Task Center event_id=%s document_id=%s",
                outline_event_id,
                outline_document_id,
            )

            outline_follow_up_task = _wait_for_matching_task(
                taskcenter_live_workflow_runtime,
                workspace_id=workspace_id,
                source_native_id=outline_document_id,
                timeout_seconds=60.0,
            )
            logger.info("Outline auto-intake follow-up task=%s", outline_follow_up_task)
            assert outline_follow_up_task["task_type"] == "outline.document.update"
            assert outline_follow_up_task["assigned_execution_family"] == "planner"

            outline_event_detail_response = taskcenter_live_workflow_runtime.request(
                "GET",
                f"/api/v1/events/{outline_event_id}",
            )
            assert outline_event_detail_response.status_code == 200
            outline_event_detail_payload = outline_event_detail_response.json()
            projected_entity_id = outline_event_detail_payload["entities"][0]["entity"]["id"]
            logger.info(
                "Outline event detail resolved projected_entity_id=%s payload=%s",
                projected_entity_id,
                outline_event_detail_payload,
            )

            episodes, facts = _wait_for_projected_graphiti_materialization(
                taskcenter_live_workflow_runtime,
                entity_id=projected_entity_id,
                query=f"{document_title} {issue_title} Outline GitLab",
                timeout_seconds=240.0,
                require_facts=False,
            )
            serialized_episodes = " ".join(episode.get("content", "") for episode in episodes)
            serialized_facts = " ".join(
                str(value)
                for fact in facts
                for value in (fact.get("name", ""), fact.get("fact", ""))
            )
            logger.info(
                "Workflow Graphiti projection episodes=%s facts=%s",
                episodes,
                facts,
            )

            assert document_title in serialized_episodes
            assert issue_title in serialized_episodes
            assert any(
                marker in serialized_facts or marker in serialized_episodes
                for marker in (document_title, issue_title, "GitLab", "Outline")
            )
        finally:
            if projected_entity_id is not None:
                blackbox_stack.request(
                    "DELETE",
                    f"{_graphiti_base_url(taskcenter_live_workflow_runtime)}/group/{projected_entity_id}",
                )
            if outline_document_id is not None:
                outline_authenticated_context.api_request(
                    "documents.delete",
                    {"id": outline_document_id},
                )
            _delete_gitlab_project_and_group(
                blackbox_stack,
                token=token,
                project_id=project_id,
                group_id=group_id,
            )
