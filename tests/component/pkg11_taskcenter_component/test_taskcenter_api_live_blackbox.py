import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.taskcenter_api_live_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def test_taskcenter_live_api_supports_core_actor_entity_task_dispatch_and_schedule_crud(
    taskcenter_live_runtime,
) -> None:
    workspace_id = str(uuid4())
    logger.info("Creating live Task Center actor/entity/task graph workspace_id=%s", workspace_id)

    actor_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/actors/",
        json_body={
            "workspace_id": workspace_id,
            "actor_kind": "human",
            "external_id": "alice",
            "display_name": "Alice Reviewer",
            "email": "alice@example.com",
            "metadata_json": {"team": "docs"},
        },
    )
    assert actor_response.status_code == 201
    actor_payload = actor_response.json()
    actor_id = actor_payload["id"]

    actor_get_response = taskcenter_live_runtime.request("GET", f"/api/v1/actors/{actor_id}")
    actor_list_response = taskcenter_live_runtime.request("GET", f"/api/v1/actors/?workspace_id={workspace_id}")
    actor_patch_response = taskcenter_live_runtime.request(
        "PATCH",
        f"/api/v1/actors/{actor_id}",
        json_body={"display_name": "Alice Lead Reviewer", "metadata_json": {"team": "platform"}},
    )
    assert actor_get_response.status_code == 200
    assert actor_list_response.status_code == 200
    assert len(actor_list_response.json()) == 1
    assert actor_patch_response.status_code == 200
    assert actor_patch_response.json()["display_name"] == "Alice Lead Reviewer"

    entity_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/entities/",
        json_body={
            "workspace_id": workspace_id,
            "ontology_type": "document",
            "canonical_name": "Architecture Notes",
            "canonical_summary": "Primary architecture planning document",
            "metadata_json": {"source": "outline"},
        },
    )
    assert entity_response.status_code == 201
    entity_payload = entity_response.json()
    entity_id = entity_payload["id"]

    alias_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/entities/{entity_id}/aliases",
        json_body={
            "alias_type": "slug",
            "alias_value": "architecture-notes",
            "source_component": "outline",
            "is_primary": True,
        },
    )
    entity_detail_response = taskcenter_live_runtime.request("GET", f"/api/v1/entities/{entity_id}")
    entity_search_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/entities/search",
        json_body={
            "workspace_id": workspace_id,
            "query": "architecture",
            "limit": 10,
        },
    )
    entity_patch_response = taskcenter_live_runtime.request(
        "PATCH",
        f"/api/v1/entities/{entity_id}",
        json_body={"canonical_summary": "Updated summary"},
    )
    assert alias_response.status_code == 201
    assert entity_detail_response.status_code == 200
    assert len(entity_detail_response.json()["aliases"]) == 1
    assert entity_search_response.status_code == 200
    assert entity_search_response.json()[0]["entity"]["id"] == entity_id
    assert entity_patch_response.status_code == 200
    assert entity_patch_response.json()["canonical_summary"] == "Updated summary"

    root_task_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/tasks/",
        json_body={
            "workspace_id": workspace_id,
            "title": "Update architecture notes",
            "objective": "Apply the reviewed edits to the local Outline document.",
            "task_type": "outline.document.update",
            "state": "ready",
            "priority": 50,
            "assigned_execution_family": "outline",
            "requested_by_actor_id": actor_id,
            "context_json": {"document_id": "doc-123"},
        },
    )
    assert root_task_response.status_code == 201
    root_task_id = root_task_response.json()["id"]

    child_task_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/tasks/",
        json_body={
            "workspace_id": workspace_id,
            "parent_task_id": root_task_id,
            "title": "Review architecture changes",
            "objective": "Collect approval notes for the document update.",
            "task_type": "review.manual",
            "state": "draft",
            "assigned_execution_family": "agent",
            "approval_policy": "manual",
            "assigned_to_actor_id": actor_id,
        },
    )
    assert child_task_response.status_code == 201
    child_task_id = child_task_response.json()["id"]

    task_entity_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/tasks/{root_task_id}/entities",
        json_body={"entity_id": entity_id, "relationship": "writes_to"},
    )
    task_edge_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/tasks/{root_task_id}/edges",
        json_body={
            "target_task_id": child_task_id,
            "edge_kind": "depends_on",
            "metadata_json": {"reason": "manual review after update"},
        },
    )
    task_message_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/tasks/{root_task_id}/messages",
        json_body={
            "actor_id": actor_id,
            "message_type": "note",
            "content": "Starting the update execution.",
            "metadata_json": {"phase": "start"},
        },
    )
    acceptance_spec_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/tasks/{root_task_id}/acceptance-specs",
        json_body={
            "check_type": "human_review",
            "check_name": "Document title updated",
            "check_config_json": {"field": "title"},
            "required": True,
            "ordinal": 1,
        },
    )
    assert task_entity_response.status_code == 201
    assert task_edge_response.status_code == 201
    assert task_message_response.status_code == 201
    assert acceptance_spec_response.status_code == 201
    acceptance_spec_id = acceptance_spec_response.json()["id"]

    acceptance_result_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/tasks/{root_task_id}/acceptance-results",
        json_body={
            "spec_id": acceptance_spec_id,
            "passed": True,
            "result_data_json": {"observed_title": "Architecture Notes"},
            "evaluated_by_actor_id": actor_id,
        },
    )
    assert acceptance_result_response.status_code == 201

    task_get_response = taskcenter_live_runtime.request("GET", f"/api/v1/tasks/{root_task_id}")
    task_list_response = taskcenter_live_runtime.request("GET", f"/api/v1/tasks/?workspace_id={workspace_id}")
    task_patch_response = taskcenter_live_runtime.request(
        "PATCH",
        f"/api/v1/tasks/{child_task_id}",
        json_body={"state": "ready", "priority": 10},
    )
    task_dag_response = taskcenter_live_runtime.request("GET", f"/api/v1/tasks/{child_task_id}/dag")
    assert task_get_response.status_code == 200
    assert task_list_response.status_code == 200
    assert len(task_list_response.json()) == 2
    assert task_patch_response.status_code == 200
    assert task_patch_response.json()["state"] == "ready"
    assert task_dag_response.status_code == 200
    task_detail_payload = task_get_response.json()
    dag_payload = task_dag_response.json()
    logger.info("Task detail=%s dag=%s", task_detail_payload, dag_payload)
    assert len(task_detail_payload["entities"]) == 1
    assert len(task_detail_payload["edges"]) == 1
    assert len(task_detail_payload["messages"]) == 1
    assert {node["id"] for node in dag_payload["nodes"]} == {root_task_id, child_task_id}
    assert len(dag_payload["edges"]) == 1

    dispatch_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/dispatches/",
        json_body={
            "task_id": child_task_id,
            "workspace_id": workspace_id,
            "target": "human",
            "execution_family": "review",
            "payload_json": {"title": "Review architecture changes", "objective": "Manual approval"},
            "state": "pending",
        },
    )
    assert dispatch_response.status_code == 201
    dispatch_id = dispatch_response.json()["id"]

    dispatch_attempt_response = taskcenter_live_runtime.request(
        "POST",
        f"/api/v1/dispatches/{dispatch_id}/attempts",
        json_body={
            "attempt_number": 1,
            "status": "acknowledged",
            "response_json": {"status": "queued_for_human"},
            "completed_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    dispatch_get_response = taskcenter_live_runtime.request("GET", f"/api/v1/dispatches/{dispatch_id}")
    dispatch_patch_response = taskcenter_live_runtime.request(
        "PATCH",
        f"/api/v1/dispatches/{dispatch_id}",
        json_body={"state": "awaiting_human"},
    )
    assert dispatch_attempt_response.status_code == 201
    assert dispatch_get_response.status_code == 200
    assert len(dispatch_get_response.json()["attempts"]) == 1
    assert dispatch_patch_response.status_code == 200
    assert dispatch_patch_response.json()["state"] == "awaiting_human"

    next_run_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    schedule_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/schedules/",
        json_body={
            "task_id": root_task_id,
            "workspace_id": workspace_id,
            "schedule_type": "interval",
            "next_run_at": next_run_at,
            "enabled": True,
            "config_json": {"interval_seconds": 300},
        },
    )
    assert schedule_response.status_code == 201
    schedule_id = schedule_response.json()["id"]

    schedule_list_response = taskcenter_live_runtime.request(
        "GET",
        f"/api/v1/schedules/?workspace_id={workspace_id}&enabled=true",
    )
    schedule_get_response = taskcenter_live_runtime.request("GET", f"/api/v1/schedules/{schedule_id}")
    schedule_patch_response = taskcenter_live_runtime.request(
        "PATCH",
        f"/api/v1/schedules/{schedule_id}",
        json_body={"enabled": False},
    )
    logger.info(
        "Dispatch detail=%s schedule_detail=%s",
        dispatch_get_response.json(),
        schedule_get_response.json(),
    )
    assert schedule_list_response.status_code == 200
    assert len(schedule_list_response.json()) == 1
    assert schedule_get_response.status_code == 200
    assert schedule_patch_response.status_code == 200
    assert schedule_patch_response.json()["enabled"] is False
