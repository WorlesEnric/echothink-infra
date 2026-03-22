import logging
import shlex
import time
from contextlib import contextmanager
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest


logger = logging.getLogger("tests.taskcenter_gitlab_webhook_live_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra, pytest.mark.infra_focus]


def _gitlab_issue_payload(*, workspace_id: str, issue_id: int, iid: int, title: str) -> dict:
    return {
        "object_kind": "issue",
        "event_type": "issue",
        "user": {
            "username": "alice",
        },
        "project": {
            "id": 4242,
            "namespace_id": workspace_id,
            "path_with_namespace": "echothink/docs",
        },
        "object_attributes": {
            "id": issue_id,
            "iid": iid,
            "title": title,
            "action": "update",
            "url": f"https://gitlab.local/echothink/docs/-/issues/{iid}",
            "created_at": "2026-03-20T09:00:00Z",
            "updated_at": "2026-03-20T09:05:00Z",
        },
        "event_created_at": "2026-03-20T09:05:00Z",
    }


def _wait_for_tasks(taskcenter_live_runtime, *, workspace_id: str, expected_count: int, timeout_seconds: float = 15.0) -> list[dict]:
    deadline = time.time() + timeout_seconds
    latest_payload: list[dict] = []
    while time.time() < deadline:
        response = taskcenter_live_runtime.request(
            "GET",
            f"/api/v1/tasks/?workspace_id={workspace_id}",
        )
        assert response.status_code == 200
        latest_payload = response.json()
        logger.info(
            "Polled live Task Center task list workspace_id=%s count=%s task_types=%s",
            workspace_id,
            len(latest_payload),
            [item.get("task_type") for item in latest_payload],
        )
        if len(latest_payload) >= expected_count:
            return latest_payload
        time.sleep(1)
    raise AssertionError(f"Workspace {workspace_id} did not reach task_count={expected_count}; latest={latest_payload}")


def _wait_for_matching_task(
    taskcenter_live_runtime,
    *,
    workspace_id: str,
    source_native_id: str,
    timeout_seconds: float = 60.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: list[dict] = []
    while time.time() < deadline:
        response = taskcenter_live_runtime.request(
            "GET",
            f"/api/v1/tasks/?workspace_id={workspace_id}",
        )
        assert response.status_code == 200
        latest_payload = response.json()
        logger.info(
            "Polled live Task Center tasks workspace_id=%s count=%s source_native_ids=%s",
            workspace_id,
            len(latest_payload),
            [item.get("context_json", {}).get("source_native_id") for item in latest_payload],
        )
        matching = next(
            (
                item
                for item in latest_payload
                if item.get("context_json", {}).get("source_native_id") == source_native_id
            ),
            None,
        )
        if matching is not None:
            return matching
        time.sleep(1)
    raise AssertionError(
        f"Workspace {workspace_id} never received Task Center task for source_native_id={source_native_id}; "
        f"latest={latest_payload}"
    )


def _wait_for_matching_event(
    taskcenter_live_runtime,
    *,
    workspace_id: str,
    source_native_id: str,
    timeout_seconds: float = 60.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: list[dict] = []
    while time.time() < deadline:
        response = taskcenter_live_runtime.request(
            "GET",
            f"/api/v1/events/?workspace_id={workspace_id}&source_component=gitlab",
        )
        assert response.status_code == 200
        latest_payload = response.json()
        logger.info(
            "Polled live Task Center events workspace_id=%s count=%s source_native_ids=%s",
            workspace_id,
            len(latest_payload),
            [item.get("source_native_id") for item in latest_payload],
        )
        matching = next(
            (item for item in latest_payload if item.get("source_native_id") == source_native_id),
            None,
        )
        if matching is not None:
            return matching
        time.sleep(1)
    raise AssertionError(
        f"Workspace {workspace_id} never received GitLab event source_native_id={source_native_id}; "
        f"latest={latest_payload}"
    )


def _gitlab_workspace_id(namespace_identifier: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"taskcenter:gitlab:{namespace_identifier}"))


def _gitlab_headers(blackbox_stack) -> dict[str, str]:
    domain = blackbox_stack.env("DOMAIN")
    return {
        "Host": f"gitlab.{domain}:8929",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Ssl": "on",
    }


def _gitlab_api_request(
    blackbox_stack,
    method: str,
    path: str,
    *,
    token: str,
    json_body=None,
    data=None,
):
    headers = _gitlab_headers(blackbox_stack)
    headers["PRIVATE-TOKEN"] = token
    return blackbox_stack.request(
        method,
        f"http://127.0.0.1:8929{path}",
        headers=headers,
        json_body=json_body,
        data=data,
        timeout_seconds=120.0,
    )


def _enable_gitlab_local_webhooks(blackbox_stack, *, token: str) -> None:
    logger.info("Enabling GitLab local webhook delivery for live Task Center integration coverage")
    settings_response = _gitlab_api_request(
        blackbox_stack,
        "PUT",
        "/api/v4/application/settings",
        token=token,
        data={"allow_local_requests_from_web_hooks_and_services": "true"},
    )
    assert settings_response.status_code == 200
    assert settings_response.json()["allow_local_requests_from_web_hooks_and_services"] is True


def _create_gitlab_group_and_project(
    blackbox_stack,
    *,
    token: str,
    group_path: str,
    project_path: str,
) -> tuple[int, int, str, dict]:
    create_group_response = _gitlab_api_request(
        blackbox_stack,
        "POST",
        "/api/v4/groups",
        token=token,
        data={
            "name": f"Blackbox Group {group_path[-8:]}",
            "path": group_path,
        },
    )
    assert create_group_response.status_code == 201
    group_payload = create_group_response.json()
    group_id = group_payload["id"]
    workspace_id = _gitlab_workspace_id(group_payload["full_path"])
    logger.info(
        "Created GitLab group group_id=%s workspace_key=%s workspace_id=%s full_payload=%s",
        group_id,
        group_payload["full_path"],
        workspace_id,
        group_payload,
    )

    create_project_response = _gitlab_api_request(
        blackbox_stack,
        "POST",
        "/api/v4/projects",
        token=token,
        data={
            "name": f"Blackbox Project {project_path[-8:]}",
            "path": project_path,
            "namespace_id": str(group_id),
            "visibility": "private",
            "initialize_with_readme": "true",
        },
    )
    assert create_project_response.status_code == 201
    project_payload = create_project_response.json()
    project_id = project_payload["id"]
    logger.info(
        "Created GitLab project project_id=%s path_with_namespace=%s default_branch=%s",
        project_id,
        project_payload["path_with_namespace"],
        project_payload["default_branch"],
    )
    return group_id, project_id, workspace_id, project_payload


def _create_gitlab_project_hook(
    blackbox_stack,
    *,
    token: str,
    project_id: int,
    taskcenter_live_auto_intake_runtime,
    issues_events: bool = False,
    merge_requests_events: bool = False,
    push_events: bool = False,
    pipeline_events: bool = False,
) -> dict:
    hook_url = (
        f"http://{taskcenter_live_auto_intake_runtime.container_name}:8000"
        "/api/v1/webhooks/gitlab"
    )
    logger.info(
        "Creating GitLab project webhook project_id=%s url=%s issues=%s merge_requests=%s push=%s pipeline=%s",
        project_id,
        hook_url,
        issues_events,
        merge_requests_events,
        push_events,
        pipeline_events,
    )
    create_hook_response = _gitlab_api_request(
        blackbox_stack,
        "POST",
        f"/api/v4/projects/{project_id}/hooks",
        token=token,
        data={
            "url": hook_url,
            "issues_events": "true" if issues_events else "false",
            "merge_requests_events": "true" if merge_requests_events else "false",
            "push_events": "true" if push_events else "false",
            "pipeline_events": "true" if pipeline_events else "false",
            "enable_ssl_verification": "false",
        },
    )
    assert create_hook_response.status_code == 201
    hook_payload = create_hook_response.json()
    logger.info("GitLab webhook created payload=%s", hook_payload)
    return hook_payload


def _delete_gitlab_project_and_group(
    blackbox_stack,
    *,
    token: str,
    project_id: int | None,
    group_id: int | None,
) -> None:
    if project_id is not None:
        _gitlab_api_request(
            blackbox_stack,
            "DELETE",
            f"/api/v4/projects/{project_id}",
            token=token,
        )
    if group_id is not None:
        _gitlab_api_request(
            blackbox_stack,
            "DELETE",
            f"/api/v4/groups/{group_id}",
            token=token,
        )


@contextmanager
def _gitlab_root_pat(blackbox_stack):
    token_name = f"taskcenter-webhook-{uuid4().hex[:8]}"
    create_runner = (
        "u=User.find_by_username('root'); "
        f"t=u.personal_access_tokens.create!(name:'{token_name}', scopes:[:api], expires_at: 7.days.from_now); "
        "puts [t.id, t.token].join('|')"
    )
    create_output = blackbox_stack.docker_exec(
        "gitlab",
        f"gitlab-rails runner {shlex.quote(create_runner)}",
        shell="/bin/bash",
        timeout_seconds=180.0,
    ).stdout
    token_line = next(line for line in create_output.splitlines() if "|" in line)
    token_id, token = token_line.strip().split("|", 1)
    logger.info("Issued temporary GitLab PAT token_name=%s token_id=%s", token_name, token_id)

    try:
        yield token
    finally:
        destroy_runner = f"PersonalAccessToken.find_by(id: {token_id})&.destroy!"
        logger.info("Revoking temporary GitLab PAT token_id=%s token_name=%s", token_id, token_name)
        blackbox_stack.docker_exec(
            "gitlab",
            f"gitlab-rails runner {shlex.quote(destroy_runner)}",
            shell="/bin/bash",
            timeout_seconds=180.0,
            check=False,
        )


def test_taskcenter_live_gitlab_webhook_persists_event_entity_and_alias(taskcenter_live_runtime) -> None:
    workspace_id = str(uuid4())
    issue_id = 100000 + int(uuid4().int % 100000)
    issue_iid = 1 + int(uuid4().int % 5000)
    issue_title = f"Docs refresh {uuid4().hex[:8]}"

    logger.info(
        "Posting live GitLab issue webhook workspace_id=%s issue_id=%s iid=%s title=%s",
        workspace_id,
        issue_id,
        issue_iid,
        issue_title,
    )
    webhook_response = taskcenter_live_runtime.request(
        "POST",
        "/api/v1/webhooks/gitlab",
        headers={"X-Gitlab-Event": "Issue Hook"},
        json_body=_gitlab_issue_payload(
            workspace_id=workspace_id,
            issue_id=issue_id,
            iid=issue_iid,
            title=issue_title,
        ),
    )
    assert webhook_response.status_code == 200
    event_ids = webhook_response.json()
    assert len(event_ids) == 1
    event_id = event_ids[0]

    events_response = taskcenter_live_runtime.request(
        "GET",
        f"/api/v1/events/?workspace_id={workspace_id}&source_component=gitlab",
    )
    entities_response = taskcenter_live_runtime.request(
        "GET",
        f"/api/v1/entities/?workspace_id={workspace_id}",
    )
    event_detail_response = taskcenter_live_runtime.request(
        "GET",
        f"/api/v1/events/{event_id}",
    )
    assert events_response.status_code == 200
    assert entities_response.status_code == 200
    assert event_detail_response.status_code == 200

    events_payload = events_response.json()
    entities_payload = entities_response.json()
    event_detail_payload = event_detail_response.json()
    logger.info(
        "GitLab webhook produced events=%s entities=%s detail=%s",
        events_payload,
        entities_payload,
        event_detail_payload,
    )
    assert len(events_payload) == 1
    assert len(entities_payload) == 1
    assert len(event_detail_payload["entities"]) == 1

    event_payload = event_detail_payload["event"]
    entity_payload = entities_payload[0]
    entity_id = entity_payload["id"]

    entity_detail_response = taskcenter_live_runtime.request(
        "GET",
        f"/api/v1/entities/{entity_id}",
    )
    assert entity_detail_response.status_code == 200
    entity_detail_payload = entity_detail_response.json()
    logger.info("GitLab live entity detail=%s", entity_detail_payload)

    assert event_payload["source_component"] == "gitlab"
    assert event_payload["source_object_type"] == "issue"
    assert event_payload["event_type"] == "update"
    assert event_payload["source_native_id"] == str(issue_id)
    assert entity_payload["ontology_type"] == "issue"
    assert entity_payload["canonical_name"] == issue_title
    assert entity_detail_payload["aliases"][0]["alias_value"] == issue_title.lower()


def test_taskcenter_live_gitlab_webhook_auto_intake_creates_follow_up_task(
    taskcenter_live_auto_intake_runtime,
) -> None:
    workspace_id = str(uuid4())
    issue_id = 100000 + int(uuid4().int % 100000)
    issue_iid = 1 + int(uuid4().int % 5000)
    issue_title = f"Auto intake docs refresh {uuid4().hex[:8]}"

    logger.info(
        "Posting live GitLab webhook with AUTO_INTAKE enabled workspace_id=%s issue_id=%s",
        workspace_id,
        issue_id,
    )
    webhook_response = taskcenter_live_auto_intake_runtime.request(
        "POST",
        "/api/v1/webhooks/gitlab",
        headers={"X-Gitlab-Event": "Issue Hook"},
        json_body=_gitlab_issue_payload(
            workspace_id=workspace_id,
            issue_id=issue_id,
            iid=issue_iid,
            title=issue_title,
        ),
    )
    assert webhook_response.status_code == 200
    event_ids = webhook_response.json()
    assert len(event_ids) == 1
    event_id = event_ids[0]

    tasks_payload = _wait_for_tasks(
        taskcenter_live_auto_intake_runtime,
        workspace_id=workspace_id,
        expected_count=1,
    )
    entities_response = taskcenter_live_auto_intake_runtime.request(
        "GET",
        f"/api/v1/entities/?workspace_id={workspace_id}",
    )
    assert entities_response.status_code == 200
    entities_payload = entities_response.json()
    assert len(entities_payload) == 1
    entity_id = entities_payload[0]["id"]

    task_payload = tasks_payload[0]
    task_id = task_payload["id"]
    task_detail_response = taskcenter_live_auto_intake_runtime.request(
        "GET",
        f"/api/v1/tasks/{task_id}",
    )
    assert task_detail_response.status_code == 200
    task_detail_payload = task_detail_response.json()
    logger.info("Live auto-intake task detail=%s", task_detail_payload)

    assert task_payload["state"] == "draft"
    assert task_payload["task_type"] == "gitlab.issue.update"
    assert task_payload["assigned_execution_family"] == "planner"
    assert task_payload["context_json"]["source_event_id"] == event_id
    assert task_payload["context_json"]["source_component"] == "gitlab"
    assert task_payload["context_json"]["source_native_id"] == str(issue_id)
    assert len(task_detail_payload["entities"]) == 1
    assert task_detail_payload["entities"][0]["entity_id"] == entity_id


def test_gitlab_real_project_issue_webhook_reaches_live_taskcenter_and_auto_intake(
    blackbox_stack,
    taskcenter_live_auto_intake_runtime,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        group_id = None
        project_id = None
        group_path = f"bbx-group-{uuid4().hex[:8]}"
        project_path = f"bbx-proj-{uuid4().hex[:8]}"
        issue_title = f"Real webhook issue {uuid4().hex[:8]}"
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
                taskcenter_live_auto_intake_runtime=taskcenter_live_auto_intake_runtime,
                issues_events=True,
            )
            assert hook_payload["issues_events"] is True
            assert hook_payload["push_events"] is False

            create_issue_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/issues",
                token=token,
                data={
                    "title": issue_title,
                    "description": "Task Center real webhook integration blackbox coverage",
                },
            )
            assert create_issue_response.status_code == 201
            issue_payload = create_issue_response.json()
            issue_id = str(issue_payload["id"])
            logger.info(
                "Created GitLab issue project_id=%s issue_id=%s iid=%s title=%s",
                project_id,
                issue_id,
                issue_payload["iid"],
                issue_payload["title"],
            )

            event_payload = _wait_for_matching_event(
                taskcenter_live_auto_intake_runtime,
                workspace_id=workspace_id,
                source_native_id=issue_id,
            )
            matching_task = _wait_for_matching_task(
                taskcenter_live_auto_intake_runtime,
                workspace_id=workspace_id,
                source_native_id=issue_id,
                timeout_seconds=60.0,
            )
            logger.info(
                "Real GitLab webhook reached Task Center event=%s task=%s",
                event_payload,
                matching_task,
            )

            assert event_payload["source_component"] == "gitlab"
            assert event_payload["source_object_type"] == "issue"
            assert event_payload["source_native_id"] == issue_id
            assert event_payload["display_name"] == issue_title
            assert matching_task["task_type"] == f"gitlab.issue.{event_payload['event_type']}"
            assert matching_task["assigned_execution_family"] == "planner"
            assert matching_task["context_json"]["source_component"] == "gitlab"
            assert matching_task["context_json"]["source_native_id"] == issue_id
        finally:
            _delete_gitlab_project_and_group(
                blackbox_stack,
                token=token,
                project_id=project_id,
                group_id=group_id,
            )


def test_gitlab_real_project_merge_request_webhook_reaches_live_taskcenter_and_auto_intake(
    blackbox_stack,
    taskcenter_live_auto_intake_runtime,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        group_id = None
        project_id = None
        group_path = f"bbx-mr-group-{uuid4().hex[:8]}"
        project_path = f"bbx-mr-proj-{uuid4().hex[:8]}"
        branch_name = f"feature-{uuid4().hex[:8]}"
        merge_request_title = f"Real webhook MR {uuid4().hex[:8]}"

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
                taskcenter_live_auto_intake_runtime=taskcenter_live_auto_intake_runtime,
                merge_requests_events=True,
            )
            assert hook_payload["merge_requests_events"] is True
            assert hook_payload["push_events"] is False

            create_branch_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/repository/branches",
                token=token,
                data={
                    "branch": branch_name,
                    "ref": project_payload["default_branch"],
                },
            )
            assert create_branch_response.status_code == 201

            create_doc_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/repository/files/docs%2Fmr-blackbox.md",
                token=token,
                data={
                    "branch": branch_name,
                    "content": "merge request webhook blackbox coverage",
                    "commit_message": "Add MR webhook doc",
                },
            )
            assert create_doc_response.status_code == 201

            create_merge_request_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/merge_requests",
                token=token,
                data={
                    "source_branch": branch_name,
                    "target_branch": project_payload["default_branch"],
                    "title": merge_request_title,
                },
            )
            assert create_merge_request_response.status_code == 201
            merge_request_payload = create_merge_request_response.json()
            merge_request_id = str(merge_request_payload["id"])
            logger.info(
                "Created GitLab merge request project_id=%s merge_request_id=%s iid=%s title=%s",
                project_id,
                merge_request_id,
                merge_request_payload["iid"],
                merge_request_payload["title"],
            )

            event_payload = _wait_for_matching_event(
                taskcenter_live_auto_intake_runtime,
                workspace_id=workspace_id,
                source_native_id=merge_request_id,
            )
            matching_task = _wait_for_matching_task(
                taskcenter_live_auto_intake_runtime,
                workspace_id=workspace_id,
                source_native_id=merge_request_id,
                timeout_seconds=60.0,
            )
            logger.info(
                "Real GitLab merge request webhook reached Task Center event=%s task=%s",
                event_payload,
                matching_task,
            )

            assert event_payload["source_component"] == "gitlab"
            assert event_payload["source_object_type"] == "merge_request"
            assert event_payload["source_native_id"] == merge_request_id
            assert event_payload["display_name"] == merge_request_title
            assert matching_task["task_type"] == f"gitlab.merge_request.{event_payload['event_type']}"
            assert matching_task["assigned_execution_family"] == "planner"
            assert matching_task["context_json"]["source_component"] == "gitlab"
            assert matching_task["context_json"]["source_native_id"] == merge_request_id
        finally:
            _delete_gitlab_project_and_group(
                blackbox_stack,
                token=token,
                project_id=project_id,
                group_id=group_id,
            )


def test_gitlab_real_project_push_webhook_reaches_live_taskcenter_and_auto_intake(
    blackbox_stack,
    taskcenter_live_auto_intake_runtime,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        group_id = None
        project_id = None
        group_path = f"bbx-push-group-{uuid4().hex[:8]}"
        project_path = f"bbx-push-proj-{uuid4().hex[:8]}"
        branch_name = f"push-{uuid4().hex[:8]}"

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
                taskcenter_live_auto_intake_runtime=taskcenter_live_auto_intake_runtime,
                push_events=True,
            )
            assert hook_payload["push_events"] is True

            create_branch_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/repository/branches",
                token=token,
                data={
                    "branch": branch_name,
                    "ref": project_payload["default_branch"],
                },
            )
            assert create_branch_response.status_code == 201

            create_doc_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/repository/files/docs%2Fpush-blackbox.md",
                token=token,
                data={
                    "branch": branch_name,
                    "content": "push webhook blackbox coverage",
                    "commit_message": "Add push webhook doc",
                },
            )
            assert create_doc_response.status_code == 201
            logger.info(
                "Created GitLab push-producing commit project_id=%s branch=%s payload=%s",
                project_id,
                branch_name,
                create_doc_response.json(),
            )

            project_native_id = str(project_id)
            event_payload = _wait_for_matching_event(
                taskcenter_live_auto_intake_runtime,
                workspace_id=workspace_id,
                source_native_id=project_native_id,
            )
            matching_task = _wait_for_matching_task(
                taskcenter_live_auto_intake_runtime,
                workspace_id=workspace_id,
                source_native_id=project_native_id,
                timeout_seconds=60.0,
            )
            logger.info(
                "Real GitLab push webhook reached Task Center event=%s task=%s",
                event_payload,
                matching_task,
            )

            assert event_payload["source_component"] == "gitlab"
            assert event_payload["source_object_type"] == "repository"
            assert event_payload["event_type"] == "push"
            assert event_payload["source_native_id"] == project_native_id
            assert event_payload["display_name"] == project_payload["path_with_namespace"]
            assert matching_task["task_type"] == "gitlab.repository.push"
            assert matching_task["assigned_execution_family"] == "planner"
            assert matching_task["context_json"]["source_component"] == "gitlab"
            assert matching_task["context_json"]["source_native_id"] == project_native_id
        finally:
            _delete_gitlab_project_and_group(
                blackbox_stack,
                token=token,
                project_id=project_id,
                group_id=group_id,
            )


def test_gitlab_real_project_pipeline_webhook_reaches_live_taskcenter_and_auto_intake(
    blackbox_stack,
    taskcenter_live_auto_intake_runtime,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        group_id = None
        project_id = None
        group_path = f"bbx-pipeline-group-{uuid4().hex[:8]}"
        project_path = f"bbx-pipeline-proj-{uuid4().hex[:8]}"
        branch_name = f"pipeline-{uuid4().hex[:8]}"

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
                taskcenter_live_auto_intake_runtime=taskcenter_live_auto_intake_runtime,
                pipeline_events=True,
            )
            assert hook_payload["pipeline_events"] is True

            create_branch_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/repository/branches",
                token=token,
                data={
                    "branch": branch_name,
                    "ref": project_payload["default_branch"],
                },
            )
            assert create_branch_response.status_code == 201

            create_ci_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/repository/files/.gitlab-ci.yml",
                token=token,
                data={
                    "branch": branch_name,
                    "content": (
                        "stages:\n"
                        "  - test\n"
                        "blackbox:\n"
                        "  stage: test\n"
                        "  script:\n"
                        "    - echo blackbox\n"
                    ),
                    "commit_message": "Add pipeline webhook CI",
                },
            )
            assert create_ci_response.status_code == 201

            create_pipeline_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/pipeline",
                token=token,
                data={"ref": branch_name},
            )
            assert create_pipeline_response.status_code == 201
            pipeline_payload = create_pipeline_response.json()
            pipeline_id = str(pipeline_payload["id"])
            logger.info(
                "Created GitLab pipeline project_id=%s pipeline_id=%s status=%s ref=%s",
                project_id,
                pipeline_id,
                pipeline_payload["status"],
                pipeline_payload["ref"],
            )

            event_payload = _wait_for_matching_event(
                taskcenter_live_auto_intake_runtime,
                workspace_id=workspace_id,
                source_native_id=pipeline_id,
            )
            matching_task = _wait_for_matching_task(
                taskcenter_live_auto_intake_runtime,
                workspace_id=workspace_id,
                source_native_id=pipeline_id,
                timeout_seconds=60.0,
            )
            logger.info(
                "Real GitLab pipeline webhook reached Task Center event=%s task=%s",
                event_payload,
                matching_task,
            )

            assert event_payload["source_component"] == "gitlab"
            assert event_payload["source_object_type"] == "pipeline"
            assert event_payload["source_native_id"] == pipeline_id
            assert matching_task["task_type"] == f"gitlab.pipeline.{event_payload['event_type']}"
            assert matching_task["assigned_execution_family"] == "planner"
            assert matching_task["context_json"]["source_component"] == "gitlab"
            assert matching_task["context_json"]["source_native_id"] == pipeline_id
        finally:
            _delete_gitlab_project_and_group(
                blackbox_stack,
                token=token,
                project_id=project_id,
                group_id=group_id,
            )
