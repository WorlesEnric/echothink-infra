import base64
import hashlib
import io
import json
import logging
import shlex
import subprocess
import tarfile
import tempfile
import time
import zipfile
from contextlib import contextmanager
from urllib.parse import urlencode
from uuid import uuid4

import pytest


logger = logging.getLogger("tests.gitlab_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra]


def _gitlab_headers(blackbox_stack) -> dict[str, str]:
    domain = blackbox_stack.env("DOMAIN")
    return {
        "Host": f"gitlab.{domain}:8929",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Ssl": "on",
    }


def _build_gitlab_registry_smoke_image(*, marker: str) -> dict[str, str | int]:
    marker_filename = "blackbox-marker.txt"
    marker_body = f"gitlab-registry-marker:{marker}\n".encode("utf-8")

    layer_buffer = io.BytesIO()
    with tarfile.open(fileobj=layer_buffer, mode="w") as tar_file:
        tar_info = tarfile.TarInfo(name=marker_filename)
        tar_info.size = len(marker_body)
        tar_info.mode = 0o644
        tar_info.mtime = 0
        tar_file.addfile(tar_info, io.BytesIO(marker_body))
    layer_bytes = layer_buffer.getvalue()
    layer_digest = f"sha256:{hashlib.sha256(layer_bytes).hexdigest()}"

    config_bytes = json.dumps(
        {
            "architecture": "amd64",
            "os": "linux",
            "rootfs": {
                "type": "layers",
                "diff_ids": [layer_digest],
            },
            "config": {},
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    config_digest = f"sha256:{hashlib.sha256(config_bytes).hexdigest()}"

    manifest_bytes = json.dumps(
        {
            "schemaVersion": 2,
            "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": {
                "mediaType": "application/vnd.oci.image.config.v1+json",
                "digest": config_digest,
                "size": len(config_bytes),
            },
            "layers": [
                {
                    "mediaType": "application/vnd.oci.image.layer.v1.tar",
                    "digest": layer_digest,
                    "size": len(layer_bytes),
                }
            ],
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")

    return {
        "marker": marker,
        "marker_filename": marker_filename,
        "layer_b64": base64.b64encode(layer_bytes).decode("ascii"),
        "layer_digest": layer_digest,
        "config_b64": base64.b64encode(config_bytes).decode("ascii"),
        "config_digest": config_digest,
        "manifest_b64": base64.b64encode(manifest_bytes).decode("ascii"),
        "manifest_media_type": "application/vnd.oci.image.manifest.v1+json",
    }


def _gitlab_api_request(
    blackbox_stack,
    method: str,
    path: str,
    *,
    token: str,
    bearer_token: bool = False,
    json_body=None,
    data=None,
):
    headers = _gitlab_headers(blackbox_stack)
    if bearer_token:
        headers["Authorization"] = f"Bearer {token}"
    else:
        headers["PRIVATE-TOKEN"] = token
    return blackbox_stack.request(
        method,
        f"http://127.0.0.1:8929{path}",
        headers=headers,
        json_body=json_body,
        data=data,
        timeout_seconds=120.0,
    )


@contextmanager
def _gitlab_root_pat(blackbox_stack):
    with _gitlab_root_pat_with_scopes(blackbox_stack, scopes=("api",)) as token:
        yield token


@contextmanager
def _gitlab_root_pat_with_scopes(blackbox_stack, *, scopes: tuple[str, ...]):
    token_name = f"blackbox-{uuid4().hex[:8]}"
    scopes_expr = ", ".join(f":{scope}" for scope in scopes)
    create_runner = (
        "u=User.find_by_username('root'); "
        f"t=u.personal_access_tokens.create!(name:'{token_name}', scopes:[{scopes_expr}], expires_at: 7.days.from_now); "
        "puts [t.id, t.token].join('|')"
    )
    create_output = blackbox_stack.docker_exec(
        "gitlab",
        f"gitlab-rails runner {shlex.quote(create_runner)}",
        shell="/bin/bash",
    ).stdout
    token_line = next(line for line in create_output.splitlines() if "|" in line)
    token_id, token = token_line.strip().split("|", 1)
    logger.info(
        "Issued temporary GitLab root PAT token_name=%s token_id=%s",
        token_name,
        token_id,
    )

    try:
        yield token
    finally:
        logger.info("Revoking temporary GitLab PAT token_id=%s token_name=%s", token_id, token_name)
        destroy_runner = f"PersonalAccessToken.find_by(id: {token_id})&.destroy!"
        blackbox_stack.docker_exec(
            "gitlab",
            f"gitlab-rails runner {shlex.quote(destroy_runner)}",
            shell="/bin/bash",
            check=False,
        )


def _gitlab_registry_push_pull_roundtrip(
    blackbox_stack,
    *,
    repo_path: str,
    tag: str,
    username: str,
    password: str,
    marker: str,
) -> dict:
    image_payload = _build_gitlab_registry_smoke_image(marker=marker)
    domain = blackbox_stack.env("DOMAIN")
    last_failure: subprocess.CompletedProcess[str] | None = None

    for repo_candidate in (repo_path, f"{repo_path}/blackbox"):
        command = f"""
set -euo pipefail
repo={shlex.quote(repo_candidate)}
tag={shlex.quote(tag)}
username={shlex.quote(username)}
password={shlex.quote(password)}
domain={shlex.quote(domain)}
layer_digest={shlex.quote(str(image_payload["layer_digest"]))}
config_digest={shlex.quote(str(image_payload["config_digest"]))}
manifest_media_type={shlex.quote(str(image_payload["manifest_media_type"]))}
marker_filename={shlex.quote(str(image_payload["marker_filename"]))}
tmpdir=$(mktemp -d)
cleanup() {{
  rm -rf "$tmpdir"
}}
trap cleanup EXIT
printf '%s' {shlex.quote(str(image_payload["layer_b64"]))} | base64 -d > "$tmpdir/layer.tar"
printf '%s' {shlex.quote(str(image_payload["config_b64"]))} | base64 -d > "$tmpdir/config.json"
printf '%s' {shlex.quote(str(image_payload["manifest_b64"]))} | base64 -d > "$tmpdir/manifest.json"

auth_json=$(curl -fsS --user "$username:$password" \\
  -H "Host: gitlab.$domain:8929" \\
  -H "X-Forwarded-Proto: https" \\
  -H "X-Forwarded-Ssl: on" \\
  "http://127.0.0.1:8929/jwt/auth?service=container_registry&scope=repository:$repo:push,pull")
token=$(printf '%s' "$auth_json" | ruby -rjson -e 'puts JSON.parse(STDIN.read).fetch("token")')

normalize_upload_url() {{
  local location="$1"
  if [[ "$location" == http://127.0.0.1:5050/* || "$location" == http://localhost:5050/* ]]; then
    printf '%s' "$location"
  elif [[ "$location" == http://* || "$location" == https://* ]]; then
    printf '%s' "$location" | sed -E 's#https?://[^/]+#http://127.0.0.1:5050#'
  else
    printf 'http://127.0.0.1:5050%s' "$location"
  fi
}}

append_digest_query() {{
  local upload_url="$1"
  local digest="$2"
  if [[ "$upload_url" == *"?"* ]]; then
    printf '%s&digest=%s' "$upload_url" "$digest"
  else
    printf '%s?digest=%s' "$upload_url" "$digest"
  fi
}}

upload_blob() {{
  local file_path="$1"
  local digest="$2"
  local start_location
  start_location=$(
    curl -fsS -D - -o /dev/null -X POST \\
      -H "Authorization: Bearer $token" \\
      "http://127.0.0.1:5050/v2/$repo/blobs/uploads/" | tr -d '\\r' | awk -F': ' '/^Location: / {{print $2}}' | tail -n 1
  )
  if [[ -z "$start_location" ]]; then
    echo "registry upload start did not return a Location header" >&2
    exit 1
  fi
  local upload_url
  upload_url=$(normalize_upload_url "$start_location")
  local patch_location
  patch_location=$(
    curl -fsS -D - -o /dev/null -X PATCH \\
      -H "Authorization: Bearer $token" \\
      -H "Content-Type: application/octet-stream" \\
      --data-binary "@$file_path" \\
      "$upload_url" | tr -d '\\r' | awk -F': ' '/^Location: / {{print $2}}' | tail -n 1
  )
  if [[ -z "$patch_location" ]]; then
    echo "registry upload patch did not return a Location header" >&2
    exit 1
  fi
  local finalized_base_url
  finalized_base_url=$(normalize_upload_url "$patch_location")
  local finalized_upload_url
  finalized_upload_url=$(append_digest_query "$finalized_base_url" "$digest")
  curl -fsS -o /dev/null -X PUT \\
    -H "Authorization: Bearer $token" \\
    "$finalized_upload_url"
}}

upload_blob "$tmpdir/layer.tar" "$layer_digest"
upload_blob "$tmpdir/config.json" "$config_digest"

curl -fsS -o /dev/null -X PUT \\
  -H "Authorization: Bearer $token" \\
  -H "Content-Type: $manifest_media_type" \\
  --data-binary "@$tmpdir/manifest.json" \\
  "http://127.0.0.1:5050/v2/$repo/manifests/$tag"

curl -fsS -H "Authorization: Bearer $token" \\
  -H "Accept: $manifest_media_type" \\
  "http://127.0.0.1:5050/v2/$repo/manifests/$tag" > "$tmpdir/pulled-manifest.json"
curl -fsS -H "Authorization: Bearer $token" \\
  "http://127.0.0.1:5050/v2/$repo/blobs/$layer_digest" > "$tmpdir/pulled-layer.tar"
tag_list_json=$(curl -fsS -H "Authorization: Bearer $token" "http://127.0.0.1:5050/v2/$repo/tags/list")
pulled_marker_b64=$(tar -xOf "$tmpdir/pulled-layer.tar" "$marker_filename" | base64 | tr -d '\\n')

printf 'PULLED_MARKER_B64=%s\\n' "$pulled_marker_b64"
printf 'MANIFEST_B64=%s\\n' "$(base64 "$tmpdir/pulled-manifest.json" | tr -d '\\n')"
printf 'TAGS_B64=%s\\n' "$(printf '%s' "$tag_list_json" | base64 | tr -d '\\n')"
"""
        completed = blackbox_stack.docker_exec(
            "gitlab",
            command,
            shell="/bin/bash",
            timeout_seconds=240.0,
            check=False,
        )
        if completed.returncode != 0:
            logger.info(
                "GitLab registry roundtrip failed for repo_candidate=%s rc=%s stdout=%s stderr=%s",
                repo_candidate,
                completed.returncode,
                completed.stdout,
                completed.stderr,
            )
            last_failure = completed
            continue

        lines = {}
        for line in completed.stdout.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            lines[key.strip()] = value.strip()

        if not {"PULLED_MARKER_B64", "MANIFEST_B64", "TAGS_B64"} <= set(lines):
            raise AssertionError(f"Failed to parse GitLab registry roundtrip output: {completed.stdout!r}")

        return {
            "repo": repo_candidate,
            "pulled_marker": base64.b64decode(lines["PULLED_MARKER_B64"]).decode("utf-8"),
            "manifest": json.loads(base64.b64decode(lines["MANIFEST_B64"]).decode("utf-8")),
            "tags": json.loads(base64.b64decode(lines["TAGS_B64"]).decode("utf-8")),
        }

    raise AssertionError(
        "GitLab registry roundtrip did not succeed for any repository path candidate; "
        f"last_stdout={last_failure.stdout if last_failure else ''!r} "
        f"last_stderr={last_failure.stderr if last_failure else ''!r}"
    )


def _gitlab_delete_project_registry_tags(blackbox_stack, *, project_id: int, token: str) -> None:
    repositories_response = _gitlab_api_request(
        blackbox_stack,
        "GET",
        f"/api/v4/projects/{project_id}/registry/repositories",
        token=token,
    )
    if repositories_response.status_code == 404:
        return
    assert repositories_response.status_code == 200

    repositories = repositories_response.json()
    logger.info(
        "Cleaning GitLab registry tags before project deletion project_id=%s repository_count=%s",
        project_id,
        len(repositories),
    )
    for repository in repositories:
        repository_id = repository["id"]
        tags_response = _gitlab_api_request(
            blackbox_stack,
            "GET",
            f"/api/v4/projects/{project_id}/registry/repositories/{repository_id}/tags",
            token=token,
        )
        assert tags_response.status_code == 200
        tags = tags_response.json()
        logger.info(
            "GitLab registry cleanup project_id=%s repository_id=%s tag_names=%s",
            project_id,
            repository_id,
            [tag["name"] for tag in tags],
        )
        for tag in tags:
            delete_tag_response = _gitlab_api_request(
                blackbox_stack,
                "DELETE",
                (
                    f"/api/v4/projects/{project_id}/registry/repositories/{repository_id}/tags/"
                    f"{tag['name']}"
                ),
                token=token,
            )
            assert delete_tag_response.status_code == 200


@contextmanager
def _gitlab_user_pat(
    blackbox_stack,
    *,
    admin_token: str,
    username_prefix: str,
):
    username = f"{username_prefix}-{uuid4().hex[:8]}"
    email = f"{username}@example.com"
    name = f"Blackbox {username_prefix}"
    password = f"Bb!9{uuid4().hex[:12]}Zz"
    token_name = f"bbx-user-{uuid4().hex[:8]}"
    create_runner = (
        "admin = User.find_by_username('root'); "
        "response = Users::CreateService.new("
        "admin, "
        "{"
        f"username: '{username}', "
        f"email: '{email}', "
        f"name: '{name}', "
        f"password: '{password}', "
        f"password_confirmation: '{password}', "
        "skip_confirmation: true, "
        "projects_limit: 10, "
        "can_create_group: false"
        "}"
        ").execute; "
        "raise response.message unless response.success?; "
        "u = response.payload[:user]; "
        f"t=u.personal_access_tokens.create!(name:'{token_name}', scopes:[:api], expires_at: 7.days.from_now); "
        "puts [u.id, t.id, t.token].join('|')"
    )
    create_output = blackbox_stack.docker_exec(
        "gitlab",
        f"gitlab-rails runner {shlex.quote(create_runner)}",
        shell="/bin/bash",
    ).stdout
    token_line = next(line for line in create_output.splitlines() if "|" in line)
    user_id, token_id, token = token_line.strip().split("|", 2)
    user_id = int(user_id)
    logger.info(
        "Created temporary GitLab user username=%s user_id=%s token_id=%s",
        username,
        user_id,
        token_id,
    )

    try:
        yield {
            "id": user_id,
            "username": username,
            "email": email,
            "token": token,
        }
    finally:
        logger.info(
            "Cleaning up temporary GitLab user username=%s user_id=%s token_id=%s",
            username,
            user_id,
            token_id,
        )
        blackbox_stack.docker_exec(
            "gitlab",
            f"gitlab-rails runner {shlex.quote(f'PersonalAccessToken.find_by(id: {token_id})&.destroy!')}",
            shell="/bin/bash",
            check=False,
        )
        blackbox_stack.docker_exec(
            "gitlab",
            f"gitlab-rails runner {shlex.quote(f'User.find_by(id: {user_id})&.destroy!')}",
            shell="/bin/bash",
            check=False,
        )


def _gitlab_add_project_member(
    blackbox_stack,
    *,
    token: str,
    project_id: int,
    user_id: int,
    access_level: int,
) -> dict:
    response = _gitlab_api_request(
        blackbox_stack,
        "POST",
        f"/api/v4/projects/{project_id}/members",
        token=token,
        data={
            "user_id": str(user_id),
            "access_level": str(access_level),
        },
    )
    assert response.status_code == 201
    payload = response.json()
    logger.info(
        "Added GitLab project member project_id=%s user_id=%s access_level=%s payload=%s",
        project_id,
        user_id,
        access_level,
        payload,
    )
    return payload


@contextmanager
def _gitlab_project_access_token(
    blackbox_stack,
    *,
    admin_token: str,
    project_id: int,
    name_prefix: str,
    access_level: int,
):
    token_name = f"{name_prefix}-{uuid4().hex[:8]}"
    query_string = urlencode(
        {
            "name": token_name,
            "access_level": str(access_level),
            "expires_at": "2027-01-01",
            "scopes[]": "api",
        },
        doseq=True,
    )
    create_response = _gitlab_api_request(
        blackbox_stack,
        "POST",
        f"/api/v4/projects/{project_id}/access_tokens?{query_string}",
        token=admin_token,
    )
    assert create_response.status_code == 201
    payload = create_response.json()
    token_id = int(payload["id"])
    logger.info(
        "Created GitLab project access token project_id=%s token_id=%s name=%s access_level=%s user_id=%s",
        project_id,
        token_id,
        token_name,
        access_level,
        payload.get("user_id"),
    )

    try:
        yield {
            "id": token_id,
            "name": token_name,
            "token": payload["token"],
            "user_id": payload.get("user_id"),
            "bearer_token": True,
        }
    finally:
        revoke_response = _gitlab_api_request(
            blackbox_stack,
            "DELETE",
            f"/api/v4/projects/{project_id}/access_tokens/{token_id}",
            token=admin_token,
        )
        logger.info(
            "Revoked GitLab project access token project_id=%s token_id=%s status=%s body=%s",
            project_id,
            token_id,
            revoke_response.status_code,
            revoke_response.text,
        )
        assert revoke_response.status_code in {200, 204}


def _wait_for_gitlab_merge_request_approvals_left(
    blackbox_stack,
    *,
    token: str,
    project_id: int,
    merge_request_iid: int,
    expected_approvals_left: int,
    timeout_seconds: float = 120.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}

    while time.time() < deadline:
        approvals_response = _gitlab_api_request(
            blackbox_stack,
            "GET",
            f"/api/v4/projects/{project_id}/merge_requests/{merge_request_iid}/approvals",
            token=token,
        )
        assert approvals_response.status_code == 200
        latest_payload = approvals_response.json()
        logger.info(
            "Polling GitLab MR approvals project_id=%s mr_iid=%s approvals_left=%s approved_by=%s payload=%s",
            project_id,
            merge_request_iid,
            latest_payload.get("approvals_left"),
            latest_payload.get("approved_by"),
            latest_payload,
        )
        if latest_payload.get("approvals_left") == expected_approvals_left:
            return latest_payload
        time.sleep(2)

    raise AssertionError(
        "GitLab merge request approvals never reached expected approvals_left "
        f"project_id={project_id} mr_iid={merge_request_iid} "
        f"expected={expected_approvals_left} latest={latest_payload}"
    )


def _gitlab_project_runner_registration_token(blackbox_stack, *, project_id: int) -> str:
    logger.info("Reading GitLab project runner registration token project_id=%s", project_id)
    show_runner = (
        f"project = Project.find({project_id}); "
        "puts project.runners_token"
    )
    output = blackbox_stack.docker_exec(
        "gitlab",
        f"gitlab-rails runner {shlex.quote(show_runner)}",
        shell="/bin/bash",
        timeout_seconds=120.0,
    ).stdout
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        raise AssertionError(f"Failed to resolve runners_token for project_id={project_id}: output={output!r}")
    token = lines[-1]
    logger.info(
        "Resolved GitLab project runner token project_id=%s token_prefix=%s",
        project_id,
        token[:8],
    )
    return token


def _gitlab_runner_network_name() -> str:
    completed = subprocess.run(
        [
            "docker",
            "inspect",
            "gitlab",
            "--format",
            "{{range $k, $_ := .NetworkSettings.Networks}}{{println $k}}{{end}}",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    candidates = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    if not candidates:
        raise AssertionError("Could not resolve any Docker networks attached to the gitlab container")
    internal_match = next((item for item in candidates if "internal" in item), candidates[0])
    logger.info("Selected GitLab runner network=%s candidates=%s", internal_match, candidates)
    return internal_match


def _wait_for_gitlab_project_runner_online(
    blackbox_stack,
    *,
    token: str,
    project_id: int,
    runner_description: str,
    runner_tag: str,
    timeout_seconds: float = 120.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: list[dict] = []
    while time.time() < deadline:
        response = _gitlab_api_request(
            blackbox_stack,
            "GET",
            f"/api/v4/projects/{project_id}/runners",
            token=token,
        )
        assert response.status_code == 200
        latest_payload = response.json()
        logger.info(
            "Polling GitLab project runners project_id=%s count=%s descriptions=%s statuses=%s",
            project_id,
            len(latest_payload),
            [item.get("description") for item in latest_payload],
            [item.get("status") for item in latest_payload],
        )
        matching = next(
            (
                item
                for item in latest_payload
                if item.get("description") == runner_description
                or runner_tag in item.get("tag_list", [])
            ),
            None,
        )
        if matching and matching.get("status") == "online":
            return matching
        time.sleep(2)
    raise AssertionError(
        "GitLab runner never reached online state "
        f"project_id={project_id} runner_description={runner_description} latest={latest_payload}"
    )


def _wait_for_gitlab_pipeline_success(
    blackbox_stack,
    *,
    token: str,
    project_id: int,
    pipeline_id: int,
    job_name: str,
    timeout_seconds: float = 240.0,
) -> tuple[dict, dict]:
    deadline = time.time() + timeout_seconds
    latest_pipeline: dict = {}
    latest_jobs: list[dict] = []
    terminal_states = {"failed", "canceled", "skipped", "manual"}
    while time.time() < deadline:
        pipeline_response = _gitlab_api_request(
            blackbox_stack,
            "GET",
            f"/api/v4/projects/{project_id}/pipelines/{pipeline_id}",
            token=token,
        )
        assert pipeline_response.status_code == 200
        latest_pipeline = pipeline_response.json()

        jobs_response = _gitlab_api_request(
            blackbox_stack,
            "GET",
            f"/api/v4/projects/{project_id}/pipelines/{pipeline_id}/jobs",
            token=token,
        )
        assert jobs_response.status_code == 200
        latest_jobs = jobs_response.json()
        matching_job = next((item for item in latest_jobs if item.get("name") == job_name), None)
        logger.info(
            "Polling GitLab pipeline project_id=%s pipeline_id=%s pipeline_status=%s job_statuses=%s",
            project_id,
            pipeline_id,
            latest_pipeline.get("status"),
            {item.get("name"): item.get("status") for item in latest_jobs},
        )

        if latest_pipeline.get("status") == "success" and matching_job and matching_job.get("status") == "success":
            return latest_pipeline, matching_job

        if latest_pipeline.get("status") in terminal_states:
            raise AssertionError(
                "GitLab pipeline reached terminal non-success state "
                f"project_id={project_id} pipeline_id={pipeline_id} "
                f"pipeline={latest_pipeline} jobs={latest_jobs}"
            )
        if matching_job and matching_job.get("status") in terminal_states:
            raise AssertionError(
                "GitLab job reached terminal non-success state "
                f"project_id={project_id} pipeline_id={pipeline_id} job={matching_job}"
            )
        time.sleep(3)

    raise AssertionError(
        "GitLab pipeline never reached success "
        f"project_id={project_id} pipeline_id={pipeline_id} pipeline={latest_pipeline} jobs={latest_jobs}"
    )


def _wait_for_gitlab_merge_request_state(
    blackbox_stack,
    *,
    token: str,
    project_id: int,
    merge_request_iid: int,
    expected_state: str,
    timeout_seconds: float = 120.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}

    while time.time() < deadline:
        merge_request_response = _gitlab_api_request(
            blackbox_stack,
            "GET",
            f"/api/v4/projects/{project_id}/merge_requests/{merge_request_iid}",
            token=token,
        )
        assert merge_request_response.status_code == 200
        latest_payload = merge_request_response.json()
        logger.info(
            "Polling GitLab merge request project_id=%s mr_iid=%s state=%s detailed_merge_status=%s merge_status=%s",
            project_id,
            merge_request_iid,
            latest_payload.get("state"),
            latest_payload.get("detailed_merge_status"),
            latest_payload.get("merge_status"),
        )
        if latest_payload.get("state") == expected_state:
            return latest_payload
        time.sleep(2)

    raise AssertionError(
        "GitLab merge request never reached expected state "
        f"project_id={project_id} mr_iid={merge_request_iid} expected={expected_state} latest={latest_payload}"
    )


def _wait_for_gitlab_merge_request_ready_to_merge(
    blackbox_stack,
    *,
    token: str,
    project_id: int,
    merge_request_iid: int,
    timeout_seconds: float = 120.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}

    while time.time() < deadline:
        merge_request_response = _gitlab_api_request(
            blackbox_stack,
            "GET",
            f"/api/v4/projects/{project_id}/merge_requests/{merge_request_iid}",
            token=token,
        )
        assert merge_request_response.status_code == 200
        latest_payload = merge_request_response.json()
        merge_status = latest_payload.get("merge_status")
        detailed_merge_status = latest_payload.get("detailed_merge_status")
        logger.info(
            "Polling GitLab merge readiness project_id=%s mr_iid=%s merge_status=%s detailed_merge_status=%s blocking_discussions=%s",
            project_id,
            merge_request_iid,
            merge_status,
            detailed_merge_status,
            latest_payload.get("blocking_discussions_resolved"),
        )
        if merge_status not in {"checking", "unchecked"} and detailed_merge_status not in {
            "preparing",
            "checking",
            "unchecked",
        }:
            return latest_payload
        time.sleep(2)

    raise AssertionError(
        "GitLab merge request never became merge-ready "
        f"project_id={project_id} mr_iid={merge_request_iid} latest={latest_payload}"
    )


@contextmanager
def _gitlab_project_shell_runner(blackbox_stack, *, token: str, project_id: int):
    runner_description = f"blackbox-shell-runner-{uuid4().hex[:10]}"
    runner_tag = f"bbx-{uuid4().hex[:8]}"
    runner_container = f"gitlab-blackbox-runner-{uuid4().hex[:8]}"
    registration_token = _gitlab_project_runner_registration_token(
        blackbox_stack,
        project_id=project_id,
    )
    network_name = _gitlab_runner_network_name()
    runner_id = None

    with tempfile.TemporaryDirectory(prefix="gitlab-runner-") as config_dir:
        register_command = [
            "docker",
            "run",
            "--rm",
            "--network",
            network_name,
            "-v",
            f"{config_dir}:/etc/gitlab-runner",
            "gitlab/gitlab-runner:alpine",
            "register",
            "--non-interactive",
            "--url",
            "http://gitlab:8929",
            "--clone-url",
            "http://gitlab:8929",
            "--registration-token",
            registration_token,
            "--executor",
            "shell",
            "--description",
            runner_description,
            "--tag-list",
            runner_tag,
            "--run-untagged=false",
            "--locked=false",
            "--access-level",
            "not_protected",
        ]
        logger.info(
            "Registering temporary GitLab shell runner project_id=%s description=%s tag=%s container=%s",
            project_id,
            runner_description,
            runner_tag,
            runner_container,
        )
        register_completed = subprocess.run(
            register_command,
            capture_output=True,
            check=True,
            text=True,
        )
        logger.info(
            "GitLab runner registration stdout=%s stderr=%s",
            register_completed.stdout.strip(),
            register_completed.stderr.strip(),
        )

        run_command = [
            "docker",
            "run",
            "-d",
            "--name",
            runner_container,
            "--network",
            network_name,
            "-v",
            f"{config_dir}:/etc/gitlab-runner",
            "gitlab/gitlab-runner:alpine",
            "run",
            "--working-directory",
            "/home/gitlab-runner",
            "--user",
            "gitlab-runner",
        ]
        run_completed = subprocess.run(
            run_command,
            capture_output=True,
            check=True,
            text=True,
        )
        logger.info(
            "Started temporary GitLab runner container=%s container_id=%s",
            runner_container,
            run_completed.stdout.strip(),
        )

        try:
            runner_payload = _wait_for_gitlab_project_runner_online(
                blackbox_stack,
                token=token,
                project_id=project_id,
                runner_description=runner_description,
                runner_tag=runner_tag,
            )
            runner_id = runner_payload.get("id")
            logger.info(
                "Temporary GitLab runner is online project_id=%s runner_id=%s payload=%s",
                project_id,
                runner_id,
                runner_payload,
            )
            yield {
                "id": runner_id,
                "description": runner_description,
                "tag": runner_tag,
                "container_name": runner_container,
            }
        finally:
            logs_completed = subprocess.run(
                ["docker", "logs", runner_container],
                capture_output=True,
                check=False,
                text=True,
            )
            logger.info(
                "GitLab runner cleanup container=%s logs=%s",
                runner_container,
                (logs_completed.stdout or logs_completed.stderr).strip()[-2000:],
            )
            subprocess.run(
                ["docker", "rm", "-f", runner_container],
                capture_output=True,
                check=False,
                text=True,
            )
            if runner_id is None:
                response = _gitlab_api_request(
                    blackbox_stack,
                    "GET",
                    f"/api/v4/projects/{project_id}/runners",
                    token=token,
                )
                if response.status_code == 200:
                    matching = next(
                        (
                            item
                            for item in response.json()
                            if item.get("description") == runner_description
                        ),
                        None,
                    )
                    if matching is not None:
                        runner_id = matching.get("id")
            if runner_id is not None:
                delete_response = _gitlab_api_request(
                    blackbox_stack,
                    "DELETE",
                    f"/api/v4/runners/{runner_id}",
                    token=token,
                )
                logger.info(
                    "Deleted temporary GitLab runner runner_id=%s status=%s body=%s",
                    runner_id,
                    delete_response.status_code,
                    delete_response.text,
                )
                assert delete_response.status_code in {202, 204}


def test_gitlab_signin_and_help_pages_are_reachable(blackbox_stack) -> None:
    headers = _gitlab_headers(blackbox_stack)
    logger.info("Checking GitLab sign-in and help pages with forwarded proxy headers=%s", headers)

    signin_response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:8929/users/sign_in",
        headers=headers,
    )
    help_response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:8929/help",
        headers=headers,
    )
    logger.info(
        "GitLab signin_html=%s help_html=%s",
        len(signin_response.text),
        len(help_response.text),
    )

    assert signin_response.status_code == 200
    assert "Sign in" in signin_response.text
    assert help_response.status_code == 200
    assert "GitLab" in help_response.text


def test_gitlab_api_remains_protected_without_an_authenticated_session(blackbox_stack) -> None:
    headers = _gitlab_headers(blackbox_stack)
    logger.info("Calling GitLab metadata/version APIs without a session to capture the current auth boundary")

    metadata_response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:8929/api/v4/metadata",
        headers=headers,
    )
    version_response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:8929/api/v4/version",
        headers=headers,
    )
    logger.info(
        "GitLab metadata_status=%s version_status=%s",
        metadata_response.status_code,
        version_response.status_code,
    )

    assert metadata_response.status_code == 401
    assert version_response.status_code == 401


def test_gitlab_root_pat_can_drive_project_issue_branch_merge_request_and_pipeline_lifecycle(
    blackbox_stack,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        project_id = None
        project_name = f"Blackbox {uuid4().hex[:8]}"
        project_path = f"bbx-{uuid4().hex[:8]}"
        issue_title = f"Blackbox issue {uuid4().hex[:6]}"
        branch_name = f"feature-{uuid4().hex[:6]}"
        merge_request_title = f"Blackbox MR {uuid4().hex[:6]}"

        version_response = _gitlab_api_request(
            blackbox_stack,
            "GET",
            "/api/v4/version",
            token=token,
        )
        assert version_response.status_code == 200
        logger.info("GitLab authenticated version payload=%s", version_response.json())

        create_project_response = _gitlab_api_request(
            blackbox_stack,
            "POST",
            "/api/v4/projects",
            token=token,
            data={
                "name": project_name,
                "path": project_path,
                "visibility": "private",
                "initialize_with_readme": "true",
            },
        )
        assert create_project_response.status_code == 201
        project_payload = create_project_response.json()
        project_id = project_payload["id"]
        logger.info(
            "Created GitLab project project_id=%s name=%s path=%s default_branch=%s",
            project_id,
            project_payload["name"],
            project_payload["path"],
            project_payload["default_branch"],
        )

        try:
            create_issue_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/issues",
                token=token,
                data={
                    "title": issue_title,
                    "description": "created by blackbox coverage",
                },
            )
            assert create_issue_response.status_code == 201
            issue_payload = create_issue_response.json()
            logger.info(
                "Created GitLab issue project_id=%s issue_id=%s iid=%s title=%s",
                project_id,
                issue_payload["id"],
                issue_payload["iid"],
                issue_payload["title"],
            )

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
            logger.info(
                "Created GitLab branch project_id=%s branch=%s payload=%s",
                project_id,
                branch_name,
                create_branch_response.json(),
            )

            create_doc_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/repository/files/docs%2Fblackbox.md",
                token=token,
                data={
                    "branch": branch_name,
                    "content": "hello from GitLab blackbox coverage",
                    "commit_message": "Add blackbox doc",
                },
            )
            assert create_doc_response.status_code == 201
            logger.info(
                "Committed GitLab docs file project_id=%s branch=%s payload=%s",
                project_id,
                branch_name,
                create_doc_response.json(),
            )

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
                    "commit_message": "Add blackbox CI",
                },
            )
            assert create_ci_response.status_code == 201
            logger.info(
                "Committed GitLab CI file project_id=%s branch=%s payload=%s",
                project_id,
                branch_name,
                create_ci_response.json(),
            )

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
            logger.info(
                "Created GitLab merge request project_id=%s mr_id=%s iid=%s state=%s",
                project_id,
                merge_request_payload["id"],
                merge_request_payload["iid"],
                merge_request_payload["state"],
            )

            create_pipeline_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/pipeline",
                token=token,
                data={"ref": branch_name},
            )
            assert create_pipeline_response.status_code == 201
            pipeline_payload = create_pipeline_response.json()
            logger.info(
                "Created GitLab pipeline project_id=%s pipeline_id=%s status=%s ref=%s",
                project_id,
                pipeline_payload["id"],
                pipeline_payload["status"],
                pipeline_payload["ref"],
            )

            pipeline_detail_response = _gitlab_api_request(
                blackbox_stack,
                "GET",
                f"/api/v4/projects/{project_id}/pipelines/{pipeline_payload['id']}",
                token=token,
            )
            assert pipeline_detail_response.status_code == 200
            pipeline_detail_payload = pipeline_detail_response.json()
            logger.info(
                "GitLab pipeline detail project_id=%s pipeline_id=%s payload=%s",
                project_id,
                pipeline_payload["id"],
                pipeline_detail_payload,
            )

            assert project_payload["path"] == project_path
            assert issue_payload["title"] == issue_title
            assert create_branch_response.json()["name"] == branch_name
            assert create_doc_response.json()["file_path"] == "docs/blackbox.md"
            assert create_ci_response.json()["file_path"] == ".gitlab-ci.yml"
            assert merge_request_payload["title"] == merge_request_title
            assert merge_request_payload["state"] == "opened"
            assert pipeline_payload["ref"] == branch_name
            assert pipeline_detail_payload["id"] == pipeline_payload["id"]
        finally:
            if project_id is not None:
                delete_project_response = _gitlab_api_request(
                    blackbox_stack,
                    "DELETE",
                    f"/api/v4/projects/{project_id}",
                    token=token,
                )
                logger.info(
                    "Deleted GitLab project project_id=%s status=%s payload=%s",
                    project_id,
                    delete_project_response.status_code,
                    delete_project_response.text,
                )
                assert delete_project_response.status_code == 202


def test_gitlab_pipeline_job_can_run_to_success_via_a_temporary_live_shell_runner(
    blackbox_stack,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        project_id = None
        project_name = f"Runner Blackbox {uuid4().hex[:8]}"
        project_path = f"bbx-runner-{uuid4().hex[:8]}"
        branch_name = f"runner-{uuid4().hex[:8]}"
        trace_marker = f"pipeline-blackbox-{uuid4().hex[:12]}"
        job_name = "blackbox_runner_job"

        create_project_response = _gitlab_api_request(
            blackbox_stack,
            "POST",
            "/api/v4/projects",
            token=token,
            data={
                "name": project_name,
                "path": project_path,
                "visibility": "private",
                "initialize_with_readme": "true",
            },
        )
        assert create_project_response.status_code == 201
        project_payload = create_project_response.json()
        project_id = project_payload["id"]
        logger.info(
            "Created GitLab project for live runner success coverage project_id=%s path=%s default_branch=%s",
            project_id,
            project_payload["path_with_namespace"],
            project_payload["default_branch"],
        )

        try:
            with _gitlab_project_shell_runner(
                blackbox_stack,
                token=token,
                project_id=project_id,
            ) as runner_payload:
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
                logger.info(
                    "Created GitLab branch for live runner test project_id=%s branch=%s",
                    project_id,
                    branch_name,
                )

                ci_content = (
                    "stages:\n"
                    "  - verify\n"
                    f"{job_name}:\n"
                    "  stage: verify\n"
                    "  tags:\n"
                    f"    - {runner_payload['tag']}\n"
                    "  script:\n"
                    f"    - echo {trace_marker}\n"
                )
                create_ci_response = _gitlab_api_request(
                    blackbox_stack,
                    "POST",
                    f"/api/v4/projects/{project_id}/repository/files/.gitlab-ci.yml",
                    token=token,
                    data={
                        "branch": branch_name,
                        "content": ci_content,
                        "commit_message": "Add live shell runner pipeline [skip ci]",
                    },
                )
                assert create_ci_response.status_code == 201
                logger.info(
                    "Committed GitLab CI definition for live runner test project_id=%s branch=%s tag=%s",
                    project_id,
                    branch_name,
                    runner_payload["tag"],
                )

                create_pipeline_response = _gitlab_api_request(
                    blackbox_stack,
                    "POST",
                    f"/api/v4/projects/{project_id}/pipeline",
                    token=token,
                    data={"ref": branch_name},
                )
                assert create_pipeline_response.status_code == 201
                pipeline_payload = create_pipeline_response.json()
                pipeline_id = pipeline_payload["id"]
                logger.info(
                    "Triggered GitLab pipeline for live runner project_id=%s pipeline_id=%s initial_status=%s",
                    project_id,
                    pipeline_id,
                    pipeline_payload["status"],
                )

                final_pipeline_payload, final_job_payload = _wait_for_gitlab_pipeline_success(
                    blackbox_stack,
                    token=token,
                    project_id=project_id,
                    pipeline_id=pipeline_id,
                    job_name=job_name,
                )
                logger.info(
                    "GitLab runner completed pipeline project_id=%s pipeline_id=%s job_id=%s",
                    project_id,
                    pipeline_id,
                    final_job_payload["id"],
                )

                trace_response = _gitlab_api_request(
                    blackbox_stack,
                    "GET",
                    f"/api/v4/projects/{project_id}/jobs/{final_job_payload['id']}/trace",
                    token=token,
                )
                assert trace_response.status_code == 200
                logger.info(
                    "Fetched GitLab job trace project_id=%s pipeline_id=%s job_id=%s trace_tail=%s",
                    project_id,
                    pipeline_id,
                    final_job_payload["id"],
                    trace_response.text[-1000:],
                )

                assert final_pipeline_payload["status"] == "success"
                assert final_job_payload["status"] == "success"
                assert trace_marker in trace_response.text
        finally:
            if project_id is not None:
                delete_project_response = _gitlab_api_request(
                    blackbox_stack,
                    "DELETE",
                    f"/api/v4/projects/{project_id}",
                    token=token,
                )
                logger.info(
                    "Deleted GitLab live runner test project project_id=%s status=%s payload=%s",
                    project_id,
                    delete_project_response.status_code,
                    delete_project_response.text,
                )
                assert delete_project_response.status_code == 202


def test_gitlab_pipeline_artifacts_can_be_downloaded_after_live_runner_success(
    blackbox_stack,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        project_id = None
        project_name = f"Artifact Blackbox {uuid4().hex[:8]}"
        project_path = f"bbx-artifact-{uuid4().hex[:8]}"
        branch_name = f"artifact-{uuid4().hex[:8]}"
        job_name = "artifact_job"
        artifact_marker = f"artifact-blackbox-{uuid4().hex[:12]}"

        create_project_response = _gitlab_api_request(
            blackbox_stack,
            "POST",
            "/api/v4/projects",
            token=token,
            data={
                "name": project_name,
                "path": project_path,
                "visibility": "private",
                "initialize_with_readme": "true",
            },
        )
        assert create_project_response.status_code == 201
        project_payload = create_project_response.json()
        project_id = project_payload["id"]
        logger.info(
            "Created GitLab project for artifact coverage project_id=%s path=%s default_branch=%s",
            project_id,
            project_payload["path_with_namespace"],
            project_payload["default_branch"],
        )

        try:
            with _gitlab_project_shell_runner(
                blackbox_stack,
                token=token,
                project_id=project_id,
            ) as runner_payload:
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
                    f"/api/v4/projects/{project_id}/repository/files/docs%2Fartifact.md",
                    token=token,
                    data={
                        "branch": branch_name,
                        "content": f"artifact source marker: {artifact_marker}",
                        "commit_message": "Add artifact coverage doc [skip ci]",
                    },
                )
                assert create_doc_response.status_code == 201

                ci_content = (
                    "stages:\n"
                    "  - verify\n"
                    f"{job_name}:\n"
                    "  stage: verify\n"
                    "  tags:\n"
                    f"    - {runner_payload['tag']}\n"
                    "  script:\n"
                    f"    - printf '%s\\n' '{artifact_marker}' > artifact.txt\n"
                    "    - cat artifact.txt\n"
                    "  artifacts:\n"
                    "    when: always\n"
                    "    paths:\n"
                    "      - artifact.txt\n"
                )
                create_ci_response = _gitlab_api_request(
                    blackbox_stack,
                    "POST",
                    f"/api/v4/projects/{project_id}/repository/files/.gitlab-ci.yml",
                    token=token,
                    data={
                        "branch": branch_name,
                        "content": ci_content,
                        "commit_message": "Add artifact pipeline [skip ci]",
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
                pipeline_id = create_pipeline_response.json()["id"]
                logger.info(
                    "Triggered GitLab artifact pipeline project_id=%s pipeline_id=%s branch=%s",
                    project_id,
                    pipeline_id,
                    branch_name,
                )

                _, final_job_payload = _wait_for_gitlab_pipeline_success(
                    blackbox_stack,
                    token=token,
                    project_id=project_id,
                    pipeline_id=pipeline_id,
                    job_name=job_name,
                )
                job_id = final_job_payload["id"]
                logger.info(
                    "GitLab artifact pipeline succeeded project_id=%s pipeline_id=%s job_id=%s",
                    project_id,
                    pipeline_id,
                    job_id,
                )

                artifact_response = _gitlab_api_request(
                    blackbox_stack,
                    "GET",
                    f"/api/v4/projects/{project_id}/jobs/{job_id}/artifacts",
                    token=token,
                )
                assert artifact_response.status_code == 200
                artifact_archive = zipfile.ZipFile(io.BytesIO(artifact_response.content))
                artifact_names = artifact_archive.namelist()
                artifact_body = artifact_archive.read("artifact.txt").decode("utf-8")
                logger.info(
                    "Downloaded GitLab artifacts project_id=%s job_id=%s names=%s artifact_body=%s",
                    project_id,
                    job_id,
                    artifact_names,
                    artifact_body,
                )

                assert "artifact.txt" in artifact_names
                assert artifact_marker in artifact_body
        finally:
            if project_id is not None:
                delete_project_response = _gitlab_api_request(
                    blackbox_stack,
                    "DELETE",
                    f"/api/v4/projects/{project_id}",
                    token=token,
                )
                logger.info(
                    "Deleted GitLab artifact coverage project project_id=%s status=%s payload=%s",
                    project_id,
                    delete_project_response.status_code,
                    delete_project_response.text,
                )
                assert delete_project_response.status_code == 202


def test_gitlab_merge_accept_plus_release_wiki_and_snippet_roundtrip(
    blackbox_stack,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        project_id = None
        project_name = f"Merge Blackbox {uuid4().hex[:8]}"
        project_path = f"bbx-merge-{uuid4().hex[:8]}"
        branch_name = f"merge-{uuid4().hex[:8]}"
        merge_request_title = f"Merge Accept {uuid4().hex[:8]}"
        merged_marker = f"merged-blackbox-{uuid4().hex[:12]}"
        tag_name = f"v1-{uuid4().hex[:6]}"
        wiki_title = f"Release Notes {uuid4().hex[:6]}"
        snippet_title = f"Snippet {uuid4().hex[:6]}"

        create_project_response = _gitlab_api_request(
            blackbox_stack,
            "POST",
            "/api/v4/projects",
            token=token,
            data={
                "name": project_name,
                "path": project_path,
                "visibility": "private",
                "initialize_with_readme": "true",
            },
        )
        assert create_project_response.status_code == 201
        project_payload = create_project_response.json()
        project_id = project_payload["id"]
        logger.info(
            "Created GitLab project for merge/release/wiki/snippet coverage project_id=%s path=%s",
            project_id,
            project_payload["path_with_namespace"],
        )

        try:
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
                f"/api/v4/projects/{project_id}/repository/files/docs%2Fmerge.md",
                token=token,
                data={
                    "branch": branch_name,
                    "content": f"merge acceptance marker: {merged_marker}",
                    "commit_message": "Add merge acceptance doc",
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
                    "remove_source_branch": "true",
                },
            )
            assert create_merge_request_response.status_code == 201
            merge_request_payload = create_merge_request_response.json()
            merge_request_iid = merge_request_payload["iid"]
            logger.info(
                "Created GitLab merge request project_id=%s mr_iid=%s title=%s",
                project_id,
                merge_request_iid,
                merge_request_title,
            )

            ready_payload = _wait_for_gitlab_merge_request_ready_to_merge(
                blackbox_stack,
                token=token,
                project_id=project_id,
                merge_request_iid=merge_request_iid,
            )
            logger.info(
                "GitLab merge request became ready project_id=%s mr_iid=%s payload=%s",
                project_id,
                merge_request_iid,
                ready_payload,
            )

            merge_response = _gitlab_api_request(
                blackbox_stack,
                "PUT",
                f"/api/v4/projects/{project_id}/merge_requests/{merge_request_iid}/merge",
                token=token,
                data={"should_remove_source_branch": "true"},
            )
            assert merge_response.status_code == 200
            logger.info(
                "Accepted GitLab merge request project_id=%s mr_iid=%s payload=%s",
                project_id,
                merge_request_iid,
                merge_response.json(),
            )

            merged_payload = _wait_for_gitlab_merge_request_state(
                blackbox_stack,
                token=token,
                project_id=project_id,
                merge_request_iid=merge_request_iid,
                expected_state="merged",
            )
            assert merged_payload["state"] == "merged"

            merged_file_response = _gitlab_api_request(
                blackbox_stack,
                "GET",
                f"/api/v4/projects/{project_id}/repository/files/docs%2Fmerge.md?ref={project_payload['default_branch']}",
                token=token,
            )
            assert merged_file_response.status_code == 200
            merged_file_payload = merged_file_response.json()
            merged_file_content = base64.b64decode(merged_file_payload["content"]).decode("utf-8")
            logger.info(
                "Verified merged file on default branch project_id=%s branch=%s content=%s",
                project_id,
                project_payload["default_branch"],
                merged_file_content,
            )
            assert merged_marker in merged_file_content

            create_tag_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/repository/tags",
                token=token,
                data={
                    "tag_name": tag_name,
                    "ref": project_payload["default_branch"],
                    "message": "tag created by blackbox coverage",
                },
            )
            assert create_tag_response.status_code == 201

            create_release_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/releases",
                token=token,
                data={
                    "name": f"Release {tag_name}",
                    "tag_name": tag_name,
                    "description": f"release marker {merged_marker}",
                },
            )
            assert create_release_response.status_code == 201
            release_payload = create_release_response.json()

            get_release_response = _gitlab_api_request(
                blackbox_stack,
                "GET",
                f"/api/v4/projects/{project_id}/releases/{tag_name}",
                token=token,
            )
            assert get_release_response.status_code == 200
            logger.info(
                "GitLab release roundtrip create=%s get=%s",
                release_payload,
                get_release_response.json(),
            )
            assert get_release_response.json()["tag_name"] == tag_name

            create_wiki_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/wikis",
                token=token,
                data={
                    "title": wiki_title,
                    "content": f"wiki marker {merged_marker}",
                    "format": "markdown",
                },
            )
            assert create_wiki_response.status_code == 201
            wiki_payload = create_wiki_response.json()

            get_wiki_response = _gitlab_api_request(
                blackbox_stack,
                "GET",
                f"/api/v4/projects/{project_id}/wikis/{wiki_payload['slug']}",
                token=token,
            )
            assert get_wiki_response.status_code == 200
            logger.info(
                "GitLab wiki roundtrip create=%s get=%s",
                wiki_payload,
                get_wiki_response.json(),
            )
            assert get_wiki_response.json()["slug"] == wiki_payload["slug"]

            create_snippet_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/snippets",
                token=token,
                data={
                    "title": snippet_title,
                    "file_name": "snippet.md",
                    "content": f"snippet marker {merged_marker}",
                    "visibility": "private",
                },
            )
            assert create_snippet_response.status_code == 201
            snippet_payload = create_snippet_response.json()

            get_snippet_response = _gitlab_api_request(
                blackbox_stack,
                "GET",
                f"/api/v4/projects/{project_id}/snippets/{snippet_payload['id']}",
                token=token,
            )
            assert get_snippet_response.status_code == 200
            logger.info(
                "GitLab snippet roundtrip create=%s get=%s",
                snippet_payload,
                get_snippet_response.json(),
            )
            assert get_snippet_response.json()["title"] == snippet_title
        finally:
            if project_id is not None:
                delete_project_response = _gitlab_api_request(
                    blackbox_stack,
                    "DELETE",
                    f"/api/v4/projects/{project_id}",
                    token=token,
                )
                logger.info(
                    "Deleted GitLab merge/release/wiki/snippet project project_id=%s status=%s payload=%s",
                    project_id,
                    delete_project_response.status_code,
                    delete_project_response.text,
                )
                assert delete_project_response.status_code == 202


def test_gitlab_generic_package_and_protected_branch_rule_roundtrip(
    blackbox_stack,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as token:
        project_id = None
        project_name = f"Package Blackbox {uuid4().hex[:8]}"
        project_path = f"bbx-package-{uuid4().hex[:8]}"
        package_name = f"bbx-pkg-{uuid4().hex[:8]}"
        package_version = "1.0.0"
        package_filename = "artifact.txt"
        package_body = f"package-marker-{uuid4().hex[:12]}"
        protected_branch_rule = "release-*"

        create_project_response = _gitlab_api_request(
            blackbox_stack,
            "POST",
            "/api/v4/projects",
            token=token,
            data={
                "name": project_name,
                "path": project_path,
                "visibility": "private",
                "initialize_with_readme": "true",
            },
        )
        assert create_project_response.status_code == 201
        project_payload = create_project_response.json()
        project_id = project_payload["id"]
        logger.info(
            "Created GitLab project for package/protected-branch coverage project_id=%s path=%s",
            project_id,
            project_payload["path_with_namespace"],
        )

        try:
            upload_package_response = _gitlab_api_request(
                blackbox_stack,
                "PUT",
                f"/api/v4/projects/{project_id}/packages/generic/{package_name}/{package_version}/{package_filename}",
                token=token,
                data=package_body,
            )
            assert upload_package_response.status_code == 201
            logger.info(
                "Uploaded GitLab generic package project_id=%s package=%s version=%s filename=%s",
                project_id,
                package_name,
                package_version,
                package_filename,
            )

            list_packages_response = _gitlab_api_request(
                blackbox_stack,
                "GET",
                f"/api/v4/projects/{project_id}/packages",
                token=token,
            )
            assert list_packages_response.status_code == 200
            listed_packages = list_packages_response.json()
            logger.info("GitLab package listing project_id=%s packages=%s", project_id, listed_packages)
            matching_package = next(
                (
                    item
                    for item in listed_packages
                    if item.get("name") == package_name and item.get("version") == package_version
                ),
                None,
            )
            assert matching_package is not None
            assert matching_package["package_type"] == "generic"

            download_package_response = _gitlab_api_request(
                blackbox_stack,
                "GET",
                f"/api/v4/projects/{project_id}/packages/generic/{package_name}/{package_version}/{package_filename}",
                token=token,
            )
            assert download_package_response.status_code == 200
            logger.info(
                "Downloaded GitLab generic package project_id=%s body=%s",
                project_id,
                download_package_response.text,
            )
            assert download_package_response.text == package_body

            protect_branch_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                f"/api/v4/projects/{project_id}/protected_branches",
                token=token,
                data={
                    "name": protected_branch_rule,
                    "push_access_level": 0,
                    "merge_access_level": 40,
                    "allow_force_push": "false",
                },
            )
            assert protect_branch_response.status_code == 201
            protected_branch_payload = protect_branch_response.json()

            list_protected_branches_response = _gitlab_api_request(
                blackbox_stack,
                "GET",
                f"/api/v4/projects/{project_id}/protected_branches",
                token=token,
            )
            assert list_protected_branches_response.status_code == 200
            listed_branch_rules = list_protected_branches_response.json()
            logger.info(
                "GitLab protected branch rules create=%s list=%s",
                protected_branch_payload,
                listed_branch_rules,
            )
            matching_rule = next(
                (item for item in listed_branch_rules if item.get("name") == protected_branch_rule),
                None,
            )
            assert matching_rule is not None
            assert matching_rule["push_access_levels"][0]["access_level"] == 0
            assert matching_rule["merge_access_levels"][0]["access_level"] == 40
            assert matching_rule["allow_force_push"] is False
        finally:
            if project_id is not None:
                delete_project_response = _gitlab_api_request(
                    blackbox_stack,
                    "DELETE",
                    f"/api/v4/projects/{project_id}",
                    token=token,
                )
                logger.info(
                    "Deleted GitLab package/protected-branch project project_id=%s status=%s payload=%s",
                    project_id,
                    delete_project_response.status_code,
                    delete_project_response.text,
                )
                assert delete_project_response.status_code == 202

def test_gitlab_protected_branch_rule_really_blocks_developer_push_and_merge(
    blackbox_stack,
) -> None:
    with _gitlab_root_pat(blackbox_stack) as root_token:
        project_id = None
        project_name = f"Protected Blackbox {uuid4().hex[:8]}"
        project_path = f"bbx-protected-{uuid4().hex[:8]}"
        feature_branch = f"feature-{uuid4().hex[:8]}"
        merge_request_title = f"Protected Merge {uuid4().hex[:8]}"
        blocked_marker = f"protected-marker-{uuid4().hex[:12]}"

        create_project_response = _gitlab_api_request(
            blackbox_stack,
            "POST",
            "/api/v4/projects",
            token=root_token,
            data={
                "name": project_name,
                "path": project_path,
                "visibility": "private",
                "initialize_with_readme": "true",
            },
        )
        assert create_project_response.status_code == 201
        project_payload = create_project_response.json()
        project_id = project_payload["id"]
        default_branch = project_payload["default_branch"]

        try:
            with _gitlab_project_access_token(
                blackbox_stack,
                admin_token=root_token,
                project_id=project_id,
                name_prefix="developer-bot",
                access_level=30,
            ) as developer_user:
                protect_branch_response = _gitlab_api_request(
                    blackbox_stack,
                    "POST",
                    f"/api/v4/projects/{project_id}/protected_branches",
                    token=root_token,
                    data={
                        "name": default_branch,
                        "push_access_level": "40",
                        "merge_access_level": "40",
                        "allow_force_push": "false",
                    },
                )
                if protect_branch_response.status_code == 201:
                    protected_branch_payload = protect_branch_response.json()
                elif protect_branch_response.status_code == 409:
                    existing_protection_response = _gitlab_api_request(
                        blackbox_stack,
                        "GET",
                        f"/api/v4/projects/{project_id}/protected_branches/{default_branch}",
                        token=root_token,
                    )
                    assert existing_protection_response.status_code == 200
                    protected_branch_payload = existing_protection_response.json()
                else:
                    assert protect_branch_response.status_code == 201
                logger.info(
                    "GitLab protected branch rule in effect project_id=%s branch=%s payload=%s",
                    project_id,
                    default_branch,
                    protected_branch_payload,
                )

                blocked_push_response = _gitlab_api_request(
                    blackbox_stack,
                    "POST",
                    f"/api/v4/projects/{project_id}/repository/files/docs%2Fblocked.md",
                    token=developer_user["token"],
                    bearer_token=developer_user["bearer_token"],
                    data={
                        "branch": default_branch,
                        "content": f"blocked direct push marker: {blocked_marker}",
                        "commit_message": "Attempt forbidden direct push",
                    },
                )
                logger.info(
                    "GitLab protected branch blocked developer push status=%s body=%s",
                    blocked_push_response.status_code,
                    blocked_push_response.text,
                )
                assert blocked_push_response.status_code in {400, 401, 403, 404}

                create_branch_response = _gitlab_api_request(
                    blackbox_stack,
                    "POST",
                    f"/api/v4/projects/{project_id}/repository/branches",
                    token=developer_user["token"],
                    bearer_token=developer_user["bearer_token"],
                    data={
                        "branch": feature_branch,
                        "ref": default_branch,
                    },
                )
                assert create_branch_response.status_code == 201

                create_feature_file_response = _gitlab_api_request(
                    blackbox_stack,
                    "POST",
                    f"/api/v4/projects/{project_id}/repository/files/docs%2Ffeature.md",
                    token=developer_user["token"],
                    bearer_token=developer_user["bearer_token"],
                    data={
                        "branch": feature_branch,
                        "content": f"feature branch marker: {blocked_marker}",
                        "commit_message": "Create feature branch file",
                    },
                )
                assert create_feature_file_response.status_code == 201

                create_merge_request_response = _gitlab_api_request(
                    blackbox_stack,
                    "POST",
                    f"/api/v4/projects/{project_id}/merge_requests",
                    token=developer_user["token"],
                    bearer_token=developer_user["bearer_token"],
                    data={
                        "source_branch": feature_branch,
                        "target_branch": default_branch,
                        "title": merge_request_title,
                        "remove_source_branch": "true",
                    },
                )
                assert create_merge_request_response.status_code == 201
                merge_request_payload = create_merge_request_response.json()
                merge_request_iid = merge_request_payload["iid"]

                ready_payload = _wait_for_gitlab_merge_request_ready_to_merge(
                    blackbox_stack,
                    token=root_token,
                    project_id=project_id,
                    merge_request_iid=merge_request_iid,
                )
                logger.info(
                    "GitLab protected MR became mergeable for maintainers project_id=%s mr_iid=%s payload=%s",
                    project_id,
                    merge_request_iid,
                    ready_payload,
                )

                blocked_merge_response = _gitlab_api_request(
                    blackbox_stack,
                    "PUT",
                    f"/api/v4/projects/{project_id}/merge_requests/{merge_request_iid}/merge",
                    token=developer_user["token"],
                    bearer_token=developer_user["bearer_token"],
                    data={"should_remove_source_branch": "true"},
                )
                logger.info(
                    "GitLab protected branch blocked developer merge status=%s body=%s",
                    blocked_merge_response.status_code,
                    blocked_merge_response.text,
                )
                assert blocked_merge_response.status_code in {401, 403, 404, 405, 406}

                merge_response = _gitlab_api_request(
                    blackbox_stack,
                    "PUT",
                    f"/api/v4/projects/{project_id}/merge_requests/{merge_request_iid}/merge",
                    token=root_token,
                    data={"should_remove_source_branch": "true"},
                )
                assert merge_response.status_code == 200

                merged_payload = _wait_for_gitlab_merge_request_state(
                    blackbox_stack,
                    token=root_token,
                    project_id=project_id,
                    merge_request_iid=merge_request_iid,
                    expected_state="merged",
                )
                assert merged_payload["state"] == "merged"

                feature_file_response = _gitlab_api_request(
                    blackbox_stack,
                    "GET",
                    f"/api/v4/projects/{project_id}/repository/files/docs%2Ffeature.md?ref={default_branch}",
                    token=root_token,
                )
                assert feature_file_response.status_code == 200
                feature_file_payload = feature_file_response.json()
                feature_file_content = base64.b64decode(feature_file_payload["content"]).decode("utf-8")
                assert blocked_marker in feature_file_content
        finally:
            if project_id is not None:
                delete_project_response = _gitlab_api_request(
                    blackbox_stack,
                    "DELETE",
                    f"/api/v4/projects/{project_id}",
                    token=root_token,
                )
                assert delete_project_response.status_code == 202


def test_gitlab_container_registry_push_pull_roundtrip_via_the_live_embedded_registry(
    blackbox_stack,
) -> None:
    with _gitlab_root_pat_with_scopes(
        blackbox_stack,
        scopes=("api", "read_registry", "write_registry"),
    ) as root_token:
        project_path = f"bbx-registry-{uuid4().hex[:8]}"
        image_tag = f"smoke-{uuid4().hex[:8]}"
        marker = f"registry-blackbox-{uuid4().hex[:12]}"
        project_id: int | None = None

        try:
            create_project_response = _gitlab_api_request(
                blackbox_stack,
                "POST",
                "/api/v4/projects",
                token=root_token,
                data={
                    "name": project_path,
                    "path": project_path,
                    "visibility": "private",
                    "initialize_with_readme": "true",
                },
            )
            assert create_project_response.status_code == 201
            project_payload = create_project_response.json()
            project_id = project_payload["id"]
            repo_path = project_payload["path_with_namespace"]
            logger.info(
                "Created GitLab project for registry coverage project_id=%s repo_path=%s tag=%s",
                project_id,
                repo_path,
                image_tag,
            )

            registry_roundtrip = _gitlab_registry_push_pull_roundtrip(
                blackbox_stack,
                repo_path=repo_path,
                tag=image_tag,
                username="root",
                password=root_token,
                marker=marker,
            )
            logger.info(
                "GitLab registry roundtrip project_id=%s repo_path=%s result=%s",
                project_id,
                repo_path,
                registry_roundtrip,
            )

            assert registry_roundtrip["pulled_marker"] == f"gitlab-registry-marker:{marker}\n"
            assert registry_roundtrip["manifest"]["schemaVersion"] == 2
            assert registry_roundtrip["manifest"]["mediaType"] == "application/vnd.oci.image.manifest.v1+json"
            assert image_tag in registry_roundtrip["tags"].get("tags", [])
        finally:
            if project_id is not None:
                _gitlab_delete_project_registry_tags(
                    blackbox_stack,
                    project_id=project_id,
                    token=root_token,
                )
                delete_project_response = _gitlab_api_request(
                    blackbox_stack,
                    "DELETE",
                    f"/api/v4/projects/{project_id}",
                    token=root_token,
                )
                assert delete_project_response.status_code == 202
