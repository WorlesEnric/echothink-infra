import logging
import shlex
from uuid import uuid4
from urllib.parse import urlsplit

import pytest


logger = logging.getLogger("tests.outline_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra, pytest.mark.infra_focus]


def _outline_headers(blackbox_stack) -> dict[str, str]:
    parsed = urlsplit(blackbox_stack.env("OUTLINE_URL"))
    return {
        "Host": parsed.netloc,
        "X-Forwarded-Proto": parsed.scheme or "https",
        "X-Forwarded-Ssl": "on" if (parsed.scheme or "https") == "https" else "off",
    }


def test_outline_root_and_auth_config_are_reachable_through_forwarded_headers(blackbox_stack) -> None:
    headers = _outline_headers(blackbox_stack)
    logger.info("Calling Outline root and auth.config using forwarded headers=%s", headers)

    root_response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:3200/",
        headers=headers,
    )
    auth_config_response = blackbox_stack.request(
        "POST",
        "http://127.0.0.1:3200/api/auth.config",
        headers=headers,
        json_body={},
    )
    auth_config_payload = auth_config_response.json()
    logger.info(
        "Outline root_html=%s auth_providers=%s",
        len(root_response.text),
        auth_config_payload["data"]["providers"],
    )

    assert root_response.status_code == 200
    assert "Outline" in root_response.text
    assert auth_config_response.status_code == 200
    assert auth_config_payload["data"]["providers"] == []


def test_outline_document_api_requires_authentication_without_a_provider(blackbox_stack) -> None:
    headers = _outline_headers(blackbox_stack)
    logger.info("Calling Outline documents.list without a session to capture the current auth barrier")

    response = blackbox_stack.request(
        "POST",
        "http://127.0.0.1:3200/api/documents.list",
        headers=headers,
        json_body={},
    )
    payload = response.json()
    logger.info("Outline documents.list returned status=%s payload=%s", response.status_code, payload)

    assert response.status_code == 401
    assert payload["error"] == "authentication_required"


def test_outline_authenticated_crud_revision_history_and_restore(outline_authenticated_context) -> None:
    title_prefix = f"Blackbox Outline {uuid4().hex[:10]}"
    version_1_title = f"{title_prefix} v1"
    version_1_text = "Version 1 body"
    version_2_title = f"{title_prefix} v2"
    version_2_text = "Version 2 body"
    version_3_title = f"{title_prefix} v3"
    version_3_text = "Version 3 body"

    logger.info(
        "Creating authenticated Outline document collection_id=%s title=%s",
        outline_authenticated_context.collection_id,
        version_1_title,
    )
    create_response = outline_authenticated_context.api_request(
        "documents.create",
        {
            "collectionId": outline_authenticated_context.collection_id,
            "title": version_1_title,
            "text": version_1_text,
            "publish": True,
        },
    )
    assert create_response.status_code == 200
    create_payload = create_response.json()
    document_id = create_payload["data"]["id"]

    info_response = outline_authenticated_context.api_request(
        "documents.info",
        {"id": document_id},
    )
    assert info_response.status_code == 200
    info_payload = info_response.json()
    logger.info(
        "Outline info document_id=%s title=%s text_length=%s",
        document_id,
        info_payload["data"]["title"],
        len(info_payload["data"].get("text") or ""),
    )
    assert info_payload["data"]["title"] == version_1_title
    assert version_1_text in info_payload["data"]["text"]

    update_v2_response = outline_authenticated_context.api_request(
        "documents.update",
        {
            "id": document_id,
            "title": version_2_title,
            "text": version_2_text,
            "publish": True,
        },
    )
    assert update_v2_response.status_code == 200
    assert update_v2_response.json()["data"]["title"] == version_2_title

    revisions_after_v2 = outline_authenticated_context.api_request(
        "revisions.list",
        {"documentId": document_id},
    )
    assert revisions_after_v2.status_code == 200
    revisions_after_v2_payload = revisions_after_v2.json()
    revisions_after_v2_data = revisions_after_v2_payload["data"]
    logger.info(
        "Outline revisions after v2 document_id=%s revision_count=%s revision_titles=%s",
        document_id,
        len(revisions_after_v2_data),
        [revision.get("title") for revision in revisions_after_v2_data],
    )
    assert len(revisions_after_v2_data) >= 1
    assert any(revision.get("title") == version_1_title for revision in revisions_after_v2_data)

    update_v3_response = outline_authenticated_context.api_request(
        "documents.update",
        {
            "id": document_id,
            "title": version_3_title,
            "text": version_3_text,
            "publish": True,
        },
    )
    assert update_v3_response.status_code == 200
    assert update_v3_response.json()["data"]["title"] == version_3_title

    revisions_after_v3 = outline_authenticated_context.api_request(
        "revisions.list",
        {"documentId": document_id},
    )
    assert revisions_after_v3.status_code == 200
    revisions_after_v3_payload = revisions_after_v3.json()
    revisions_after_v3_data = revisions_after_v3_payload["data"]
    logger.info(
        "Outline revisions after v3 document_id=%s revision_count=%s revision_titles=%s",
        document_id,
        len(revisions_after_v3_data),
        [revision.get("title") for revision in revisions_after_v3_data],
    )
    revision_to_restore = next(
        (
            revision
            for revision in revisions_after_v3_data
            if revision.get("title") == version_2_title
        ),
        None,
    )
    assert revision_to_restore is not None
    revision_id_to_restore = revision_to_restore["id"]

    restore_response = outline_authenticated_context.api_request(
        "documents.restore",
        {
            "id": document_id,
            "revisionId": revision_id_to_restore,
        },
    )
    assert restore_response.status_code == 200
    restore_payload = restore_response.json()
    logger.info(
        "Outline restore document_id=%s revision_id=%s restored_title=%s",
        document_id,
        revision_id_to_restore,
        restore_payload["data"]["title"],
    )

    restored_info_response = outline_authenticated_context.api_request(
        "documents.info",
        {"id": document_id},
    )
    assert restored_info_response.status_code == 200
    restored_info_payload = restored_info_response.json()
    assert restored_info_payload["data"]["title"] == version_2_title
    assert version_2_text in restored_info_payload["data"]["text"]

    delete_response = outline_authenticated_context.api_request(
        "documents.delete",
        {"id": document_id},
    )
    assert delete_response.status_code == 200
    logger.info("Outline delete document_id=%s payload=%s", document_id, delete_response.json())
    assert delete_response.json()["success"] is True

    deleted_info_response = outline_authenticated_context.api_request(
        "documents.info",
        {"id": document_id},
    )
    deleted_info_payload = deleted_info_response.json()
    logger.info(
        "Outline info after delete document_id=%s status=%s payload=%s",
        document_id,
        deleted_info_response.status_code,
        deleted_info_payload,
    )
    assert deleted_info_response.status_code == 200
    assert deleted_info_payload["data"]["id"] == document_id
    assert deleted_info_payload["data"]["deletedAt"] is not None
    assert deleted_info_payload["policies"][0]["abilities"]["restore"] is True


def test_outline_authenticated_collection_search_and_attachment_redirect_roundtrip(
    outline_authenticated_context,
) -> None:
    suffix = uuid4().hex[:10]
    collection_name = f"Blackbox Collection {suffix}"
    document_title = f"Blackbox Search {suffix}"
    document_text = "Outline advanced blackbox document body"
    attachment_body = f"outline-attachment-{uuid4().hex[:8]}"

    logger.info("Creating an authenticated Outline collection name=%s", collection_name)
    create_collection_response = outline_authenticated_context.api_request(
        "collections.create",
        {"name": collection_name},
    )
    assert create_collection_response.status_code == 200
    collection_payload = create_collection_response.json()["data"]
    collection_id = collection_payload["id"]

    list_collections_response = outline_authenticated_context.api_request("collections.list", {})
    assert list_collections_response.status_code == 200
    list_collections_payload = list_collections_response.json()["data"]
    logger.info(
        "Outline collection roundtrip created_id=%s collection_names=%s",
        collection_id,
        [item["name"] for item in list_collections_payload],
    )
    assert any(item["id"] == collection_id for item in list_collections_payload)

    create_document_response = outline_authenticated_context.api_request(
        "documents.create",
        {
            "collectionId": collection_id,
            "title": document_title,
            "text": document_text,
            "publish": True,
        },
    )
    assert create_document_response.status_code == 200
    document_payload = create_document_response.json()["data"]
    document_id = document_payload["id"]

    search_response = outline_authenticated_context.api_request(
        "documents.search",
        {"query": suffix},
    )
    assert search_response.status_code == 200
    search_payload = search_response.json()
    logger.info("Outline document search payload=%s", search_payload)
    assert any(item["document"]["id"] == document_id for item in search_payload["data"])

    attachment_create_response = outline_authenticated_context.api_request(
        "attachments.create",
        {
            "name": "probe.txt",
            "contentType": "text/plain",
            "size": len(attachment_body),
        },
    )
    assert attachment_create_response.status_code == 200
    attachment_payload = attachment_create_response.json()["data"]
    attachment_id = attachment_payload["attachment"]["id"]
    object_key = attachment_payload["form"]["key"]
    logger.info(
        "Outline attachment prepared attachment_id=%s object_key=%s upload_url=%s",
        attachment_id,
        object_key,
        attachment_payload["uploadUrl"],
    )

    upload_roundtrip = outline_authenticated_context.stack.docker_exec(
        "echothink-minio",
        (
            'mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && '
            f"printf '%s' {shlex.quote(attachment_body)} | "
            f"mc pipe {shlex.quote(f'local/outline-data/{object_key}')} >/dev/null && "
            f"mc cat {shlex.quote(f'local/outline-data/{object_key}')}"
        ),
        shell="/bin/bash",
    )
    logger.info("Outline attachment object upload roundtrip body=%s", upload_roundtrip.stdout.strip())
    assert upload_roundtrip.stdout.strip() == attachment_body

    redirect_response = outline_authenticated_context.stack.request(
        "GET",
        f"{outline_authenticated_context.base_url}{attachment_payload['attachment']['url']}",
        headers=outline_authenticated_context.headers,
        follow_redirects=False,
    )
    logger.info(
        "Outline attachment redirect status=%s location=%s",
        redirect_response.status_code,
        redirect_response.headers.get("Location"),
    )
    assert redirect_response.status_code == 302
    assert "outline-data" in redirect_response.headers["Location"]
    assert object_key in redirect_response.headers["Location"]
