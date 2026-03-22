import logging
import json
import socket
import subprocess
import time
from contextlib import contextmanager
from uuid import uuid4

import pytest
from websockets.sync.client import connect

from tests.fixtures.blackbox import _psql_admin


logger = logging.getLogger("tests.supabase_blackbox")
pytestmark = [pytest.mark.component, pytest.mark.blackbox, pytest.mark.infra, pytest.mark.infra_focus]


def _auth_headers(jwt_token: str) -> dict[str, str]:
    return {
        "apikey": jwt_token,
        "Authorization": f"Bearer {jwt_token}",
    }


def _rest_headers(*, apikey: str, bearer_token: str) -> dict[str, str]:
    return {
        "apikey": apikey,
        "Authorization": f"Bearer {bearer_token}",
        "Prefer": "return=representation",
    }


def _signup_user(blackbox_stack, *, email: str) -> dict:
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")
    logger.info("Signing up Supabase user email=%s for authenticated REST probing", email)
    response = blackbox_stack.request(
        "POST",
        "http://127.0.0.1:8000/auth/v1/signup",
        headers=_auth_headers(anon_key),
        json_body={
            "email": email,
            "password": "Password123!",
        },
    )
    payload = response.json()
    logger.info(
        "Supabase signup email=%s status=%s user_id=%s access_token=%s",
        email,
        response.status_code,
        payload["user"]["id"],
        bool(payload.get("access_token")),
    )
    assert response.status_code == 200
    assert payload["access_token"]
    return payload


@contextmanager
def _temporary_rls_table(blackbox_stack):
    table_name = f"test_{uuid4().hex[:10]}"
    logger.info("Creating temporary Supabase PostgREST table=%s with authenticated-only RLS", table_name)
    _psql_admin(
        blackbox_stack.env_values,
        db_name="supabase",
        sql=f"""
CREATE TABLE public.{table_name} (
    id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
    owner_id uuid NOT NULL DEFAULT auth.uid(),
    title text NOT NULL,
    done boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);

GRANT USAGE ON SCHEMA public TO authenticated;
GRANT ALL ON TABLE public.{table_name} TO authenticated;

ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY;

CREATE POLICY "{table_name}_select_own"
ON public.{table_name}
FOR SELECT
TO authenticated
USING (owner_id = auth.uid());

CREATE POLICY "{table_name}_insert_own"
ON public.{table_name}
FOR INSERT
TO authenticated
WITH CHECK (owner_id = auth.uid());

CREATE POLICY "{table_name}_update_own"
ON public.{table_name}
FOR UPDATE
TO authenticated
USING (owner_id = auth.uid())
WITH CHECK (owner_id = auth.uid());

CREATE POLICY "{table_name}_delete_own"
ON public.{table_name}
FOR DELETE
TO authenticated
USING (owner_id = auth.uid());

NOTIFY pgrst, 'reload schema';
""",
    )
    try:
        yield table_name
    finally:
        logger.info("Dropping temporary Supabase PostgREST table=%s and reloading schema cache", table_name)
        _psql_admin(
            blackbox_stack.env_values,
            db_name="supabase",
            sql=f"""
DROP TABLE IF EXISTS public.{table_name} CASCADE;
NOTIFY pgrst, 'reload schema';
""",
        )


def _wait_for_postgrest_insert(
    blackbox_stack,
    *,
    table_name: str,
    access_token: str,
    title: str,
    timeout_seconds: float = 10.0,
):
    deadline = time.time() + timeout_seconds
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")
    latest_response = None

    while time.time() < deadline:
        latest_response = blackbox_stack.request(
            "POST",
            f"http://127.0.0.1:8000/rest/v1/{table_name}",
            headers=_rest_headers(apikey=anon_key, bearer_token=access_token),
            json_body={"title": title},
        )
        logger.info(
            "Supabase PostgREST insert table=%s status=%s payload=%s",
            table_name,
            latest_response.status_code,
            latest_response.text,
        )
        if latest_response.status_code == 201:
            return latest_response
        time.sleep(1)

    raise AssertionError(
        f"Supabase PostgREST insert never reached 201 for table={table_name}: "
        f"last_status={latest_response.status_code if latest_response else 'n/a'} "
        f"last_body={latest_response.text if latest_response else 'n/a'}"
    )


def _wait_for_postgrest_table_visibility(
    blackbox_stack,
    *,
    table_name: str,
    bearer_token: str,
    timeout_seconds: float = 10.0,
) -> None:
    deadline = time.time() + timeout_seconds
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")
    latest_status = None
    latest_body = ""

    while time.time() < deadline:
        response = blackbox_stack.request(
            "GET",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?select=*&limit=1",
            headers=_rest_headers(apikey=anon_key, bearer_token=bearer_token),
        )
        latest_status = response.status_code
        latest_body = response.text
        logger.info(
            "Waiting for Supabase PostgREST schema cache table=%s status=%s body=%s",
            table_name,
            latest_status,
            latest_body,
        )
        if latest_status != 404:
            return
        time.sleep(1)

    raise AssertionError(
        f"Supabase PostgREST schema cache never exposed table={table_name}; "
        f"last_status={latest_status} last_body={latest_body}"
    )


def _supabase_realtime_container_ip() -> str:
    completed = subprocess.run(
        [
            "docker",
            "inspect",
            "supabase-realtime",
            "--format",
            "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    container_ip = completed.stdout.strip()
    if not container_ip:
        raise AssertionError("Failed to resolve supabase-realtime container IP")
    return container_ip


def _ensure_supabase_realtime_is_bootstrapped(blackbox_stack) -> None:
    logger.info(
        "Bootstrapping Supabase realtime prerequisites (schema, publication, tenant migrations) "
        "for the self-hosted stack"
    )
    _psql_admin(
        blackbox_stack.env_values,
        db_name="supabase",
        sql="""
CREATE SCHEMA IF NOT EXISTS realtime AUTHORIZATION supabase_admin;
ALTER SCHEMA realtime OWNER TO supabase_admin;
GRANT USAGE, CREATE ON SCHEMA realtime TO supabase_admin;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'supabase_realtime') THEN
    CREATE PUBLICATION supabase_realtime;
  END IF;
END $$;
""",
    )
    completed = blackbox_stack.docker_exec(
        "supabase-realtime",
        (
            "/app/bin/realtime rpc "
            "'alias Realtime.Tenants; "
            'tenant = Tenants.get_tenant_by_external_id("realtime-dev"); '
            "IO.inspect(Realtime.Tenants.Migrations.run_migrations(tenant))'"
        ),
        shell="/bin/sh",
    )
    logger.info("Supabase realtime migration bootstrap output=%s", completed.stdout.strip())
    assert ":ok" in completed.stdout or ":noop" in completed.stdout


@contextmanager
def _temporary_realtime_table(blackbox_stack):
    _ensure_supabase_realtime_is_bootstrapped(blackbox_stack)
    table_name = f"rt_{uuid4().hex[:10]}"
    logger.info("Creating temporary Supabase realtime table=%s and attaching it to publication", table_name)
    _psql_admin(
        blackbox_stack.env_values,
        db_name="supabase",
        sql=f"""
CREATE TABLE public.{table_name} (
    id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
    title text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

GRANT USAGE ON SCHEMA public TO anon, authenticated;
GRANT SELECT, INSERT ON TABLE public.{table_name} TO anon, authenticated;

ALTER TABLE public.{table_name} REPLICA IDENTITY FULL;
ALTER PUBLICATION supabase_realtime ADD TABLE public.{table_name};

NOTIFY pgrst, 'reload schema';
""",
    )
    try:
        yield table_name
    finally:
        logger.info("Dropping temporary Supabase realtime table=%s", table_name)
        _psql_admin(
            blackbox_stack.env_values,
            db_name="supabase",
            sql=f"""
DROP TABLE IF EXISTS public.{table_name} CASCADE;
NOTIFY pgrst, 'reload schema';
""",
        )


def _wait_for_realtime_message(
    websocket,
    *,
    topic: str,
    timeout_seconds: float = 20.0,
    accepted_events: set[str] | None = None,
) -> dict:
    deadline = time.time() + timeout_seconds
    latest_payload: dict = {}
    accepted = accepted_events or {"phx_reply", "postgres_changes", "INSERT"}
    while time.time() < deadline:
        latest_payload = json.loads(websocket.recv(timeout=timeout_seconds))
        logger.info("Supabase realtime received payload=%s", latest_payload)
        if latest_payload.get("topic") == topic and latest_payload.get("event") in accepted:
            return latest_payload
    raise AssertionError(f"Timed out waiting for realtime message topic={topic}: latest={latest_payload}")


def test_supabase_auth_signup_roundtrip_returns_access_token(blackbox_stack) -> None:
    email = f"blackbox-supabase-{uuid4().hex[:10]}@example.com"
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")
    signup_payload = _signup_user(blackbox_stack, email=email)
    assert signup_payload["user"]["email"] == email

    logger.info("Reading the authenticated Supabase user profile with the issued access token")
    user_response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:8000/auth/v1/user",
        headers={
            "apikey": anon_key,
            "Authorization": f"Bearer {signup_payload['access_token']}",
        },
    )
    user_payload = user_response.json()
    logger.info("User lookup returned id=%s email=%s", user_payload["id"], user_payload["email"])

    assert user_response.status_code == 200
    assert user_payload["email"] == email


def test_supabase_authenticated_postgrest_crud_roundtrip_and_rls_isolation(blackbox_stack) -> None:
    first_email = f"blackbox-supabase-primary-{uuid4().hex[:10]}@example.com"
    second_email = f"blackbox-supabase-secondary-{uuid4().hex[:10]}@example.com"
    first_signup = _signup_user(blackbox_stack, email=first_email)
    second_signup = _signup_user(blackbox_stack, email=second_email)
    first_access_token = first_signup["access_token"]
    second_access_token = second_signup["access_token"]
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")

    with _temporary_rls_table(blackbox_stack) as table_name:
        create_response = _wait_for_postgrest_insert(
            blackbox_stack,
            table_name=table_name,
            access_token=first_access_token,
            title="hello from first user",
        )
        created_row = create_response.json()[0]
        row_id = created_row["id"]
        logger.info(
            "Supabase created row table=%s row_id=%s owner_id=%s",
            table_name,
            row_id,
            created_row["owner_id"],
        )

        read_as_first_user = blackbox_stack.request(
            "GET",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?select=*&id=eq.{row_id}",
            headers=_rest_headers(apikey=anon_key, bearer_token=first_access_token),
        )
        logger.info(
            "Supabase read as owner table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            read_as_first_user.status_code,
            read_as_first_user.text,
        )
        assert read_as_first_user.status_code == 200
        assert read_as_first_user.json()[0]["title"] == "hello from first user"

        read_as_second_user = blackbox_stack.request(
            "GET",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?select=*&id=eq.{row_id}",
            headers=_rest_headers(apikey=anon_key, bearer_token=second_access_token),
        )
        logger.info(
            "Supabase read as different user table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            read_as_second_user.status_code,
            read_as_second_user.text,
        )
        assert read_as_second_user.status_code == 200
        assert read_as_second_user.json() == []

        blocked_update_response = blackbox_stack.request(
            "PATCH",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?id=eq.{row_id}",
            headers=_rest_headers(apikey=anon_key, bearer_token=second_access_token),
            json_body={"title": "malicious update attempt"},
        )
        logger.info(
            "Supabase update as different user table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            blocked_update_response.status_code,
            blocked_update_response.text,
        )
        assert blocked_update_response.status_code == 200
        assert blocked_update_response.json() == []

        blocked_delete_response = blackbox_stack.request(
            "DELETE",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?id=eq.{row_id}",
            headers=_rest_headers(apikey=anon_key, bearer_token=second_access_token),
        )
        logger.info(
            "Supabase delete as different user table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            blocked_delete_response.status_code,
            blocked_delete_response.text,
        )
        assert blocked_delete_response.status_code == 200
        assert blocked_delete_response.json() == []

        update_response = blackbox_stack.request(
            "PATCH",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?id=eq.{row_id}",
            headers=_rest_headers(apikey=anon_key, bearer_token=first_access_token),
            json_body={"title": "updated by owner", "done": True},
        )
        logger.info(
            "Supabase update as owner table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            update_response.status_code,
            update_response.text,
        )
        assert update_response.status_code == 200
        assert update_response.json()[0]["title"] == "updated by owner"
        assert update_response.json()[0]["done"] is True

        delete_response = blackbox_stack.request(
            "DELETE",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?id=eq.{row_id}",
            headers=_rest_headers(apikey=anon_key, bearer_token=first_access_token),
        )
        logger.info(
            "Supabase delete as owner table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            delete_response.status_code,
            delete_response.text,
        )
        assert delete_response.status_code == 200
        assert delete_response.json()[0]["id"] == row_id

        list_after_delete = blackbox_stack.request(
            "GET",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?select=*",
            headers=_rest_headers(apikey=anon_key, bearer_token=first_access_token),
        )
        logger.info(
            "Supabase list after delete table=%s status=%s payload=%s",
            table_name,
            list_after_delete.status_code,
            list_after_delete.text,
        )
        assert list_after_delete.status_code == 200
        assert list_after_delete.json() == []


def test_supabase_storage_service_role_status_is_reachable(blackbox_stack) -> None:
    service_role_key = blackbox_stack.env("SUPABASE_SERVICE_ROLE_KEY")
    logger.info("Probing Supabase storage status endpoint with the configured service-role JWT")

    response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:8000/storage/v1/status",
        headers=_auth_headers(service_role_key),
    )
    logger.info("Storage probe returned status=%s body=%r", response.status_code, response.text)

    assert response.status_code == 200


def test_supabase_storage_bucket_object_signed_url_and_cleanup_roundtrip(blackbox_stack) -> None:
    service_role_key = blackbox_stack.env("SUPABASE_SERVICE_ROLE_KEY")
    bucket_name = f"blackbox-storage-{uuid4().hex[:10]}"
    base_url = "http://127.0.0.1:8000/storage/v1"
    auth_headers = _auth_headers(service_role_key)
    object_path = "sample.txt"
    object_body = "hello-storage-blackbox"
    logger.info(
        "Creating Supabase storage bucket=%s and exercising object upload/download/signed-url/delete",
        bucket_name,
    )

    create_bucket_response = blackbox_stack.request(
        "POST",
        f"{base_url}/bucket",
        headers=auth_headers,
        json_body={
            "id": bucket_name,
            "name": bucket_name,
            "public": False,
        },
    )
    logger.info(
        "Supabase storage create bucket status=%s body=%s",
        create_bucket_response.status_code,
        create_bucket_response.text,
    )
    assert create_bucket_response.status_code == 200

    list_buckets_response = blackbox_stack.request(
        "GET",
        f"{base_url}/bucket",
        headers=auth_headers,
    )
    logger.info(
        "Supabase storage list buckets status=%s bucket_count=%s",
        list_buckets_response.status_code,
        len(list_buckets_response.json()),
    )
    assert list_buckets_response.status_code == 200
    assert any(bucket["id"] == bucket_name for bucket in list_buckets_response.json())

    upload_response = blackbox_stack.request(
        "POST",
        f"{base_url}/object/{bucket_name}/{object_path}",
        headers={
            **auth_headers,
            "Content-Type": "text/plain",
        },
        data=object_body.encode("utf-8"),
    )
    logger.info(
        "Supabase storage upload status=%s body=%s",
        upload_response.status_code,
        upload_response.text,
    )
    assert upload_response.status_code == 200

    download_response = blackbox_stack.request(
        "GET",
        f"{base_url}/object/{bucket_name}/{object_path}",
        headers=auth_headers,
    )
    logger.info(
        "Supabase storage download status=%s body=%s",
        download_response.status_code,
        download_response.text,
    )
    assert download_response.status_code == 200
    assert download_response.text == object_body

    signed_url_response = blackbox_stack.request(
        "POST",
        f"{base_url}/object/sign/{bucket_name}/{object_path}",
        headers=auth_headers,
        json_body={"expiresIn": 60},
    )
    signed_url_payload = signed_url_response.json()
    logger.info(
        "Supabase storage sign status=%s signed_url=%s",
        signed_url_response.status_code,
        signed_url_payload.get("signedURL"),
    )
    assert signed_url_response.status_code == 200
    assert signed_url_payload["signedURL"].startswith(f"/object/sign/{bucket_name}/{object_path}")

    signed_fetch_response = blackbox_stack.request(
        "GET",
        f"{base_url}{signed_url_payload['signedURL']}",
        headers={"apikey": service_role_key},
    )
    logger.info(
        "Supabase storage signed fetch status=%s body=%s",
        signed_fetch_response.status_code,
        signed_fetch_response.text,
    )
    assert signed_fetch_response.status_code == 200
    assert signed_fetch_response.text == object_body

    delete_object_response = blackbox_stack.request(
        "DELETE",
        f"{base_url}/object/{bucket_name}/{object_path}",
        headers=auth_headers,
    )
    logger.info(
        "Supabase storage delete object status=%s body=%s",
        delete_object_response.status_code,
        delete_object_response.text,
    )
    assert delete_object_response.status_code == 200

    delete_bucket_response = blackbox_stack.request(
        "DELETE",
        f"{base_url}/bucket/{bucket_name}",
        headers=auth_headers,
    )
    logger.info(
        "Supabase storage delete bucket status=%s body=%s",
        delete_bucket_response.status_code,
        delete_bucket_response.text,
    )
    assert delete_bucket_response.status_code == 200


def test_supabase_storage_respects_public_and_private_bucket_read_boundaries(blackbox_stack) -> None:
    service_role_key = blackbox_stack.env("SUPABASE_SERVICE_ROLE_KEY")
    base_url = "http://127.0.0.1:8000/storage/v1"
    auth_headers = _auth_headers(service_role_key)
    public_bucket = f"blackbox-public-{uuid4().hex[:10]}"
    private_bucket = f"blackbox-private-{uuid4().hex[:10]}"
    object_path = "visibility.txt"
    public_body = "public-object-visible-without-auth"
    private_body = "private-object-requires-service-role"

    logger.info(
        "Creating public/private storage buckets public_bucket=%s private_bucket=%s to verify read boundaries",
        public_bucket,
        private_bucket,
    )

    try:
        for bucket_name, is_public in ((public_bucket, True), (private_bucket, False)):
            create_bucket_response = blackbox_stack.request(
                "POST",
                f"{base_url}/bucket",
                headers=auth_headers,
                json_body={
                    "id": bucket_name,
                    "name": bucket_name,
                    "public": is_public,
                },
            )
            logger.info(
                "Supabase storage create bucket=%s public=%s status=%s body=%s",
                bucket_name,
                is_public,
                create_bucket_response.status_code,
                create_bucket_response.text,
            )
            assert create_bucket_response.status_code == 200

        public_upload_response = blackbox_stack.request(
            "POST",
            f"{base_url}/object/{public_bucket}/{object_path}",
            headers={**auth_headers, "Content-Type": "text/plain"},
            data=public_body.encode("utf-8"),
        )
        logger.info(
            "Supabase storage public upload status=%s body=%s",
            public_upload_response.status_code,
            public_upload_response.text,
        )
        assert public_upload_response.status_code == 200

        private_upload_response = blackbox_stack.request(
            "POST",
            f"{base_url}/object/{private_bucket}/{object_path}",
            headers={**auth_headers, "Content-Type": "text/plain"},
            data=private_body.encode("utf-8"),
        )
        logger.info(
            "Supabase storage private upload status=%s body=%s",
            private_upload_response.status_code,
            private_upload_response.text,
        )
        assert private_upload_response.status_code == 200

        public_anon_fetch = blackbox_stack.request(
            "GET",
            f"{base_url}/object/public/{public_bucket}/{object_path}",
            headers={"apikey": blackbox_stack.env("SUPABASE_ANON_KEY")},
        )
        logger.info(
            "Supabase storage public anonymous fetch status=%s body=%s",
            public_anon_fetch.status_code,
            public_anon_fetch.text,
        )
        assert public_anon_fetch.status_code == 200
        assert public_anon_fetch.text == public_body

        private_anon_fetch = blackbox_stack.request(
            "GET",
            f"{base_url}/object/{private_bucket}/{object_path}",
            headers=_auth_headers(blackbox_stack.env("SUPABASE_ANON_KEY")),
        )
        logger.info(
            "Supabase storage private anonymous fetch status=%s body=%s",
            private_anon_fetch.status_code,
            private_anon_fetch.text,
        )
        assert private_anon_fetch.status_code in {400, 401, 403}

        private_service_fetch = blackbox_stack.request(
            "GET",
            f"{base_url}/object/{private_bucket}/{object_path}",
            headers=auth_headers,
        )
        logger.info(
            "Supabase storage private service-role fetch status=%s body=%s",
            private_service_fetch.status_code,
            private_service_fetch.text,
        )
        assert private_service_fetch.status_code == 200
        assert private_service_fetch.text == private_body
    finally:
        for bucket_name in (public_bucket, private_bucket):
            blackbox_stack.request(
                "DELETE",
                f"{base_url}/object/{bucket_name}/{object_path}",
                headers=auth_headers,
            )
            blackbox_stack.request(
                "DELETE",
                f"{base_url}/bucket/{bucket_name}",
                headers=auth_headers,
            )


def test_supabase_private_bucket_rejects_anon_object_upload_and_delete(blackbox_stack) -> None:
    service_role_key = blackbox_stack.env("SUPABASE_SERVICE_ROLE_KEY")
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")
    base_url = "http://127.0.0.1:8000/storage/v1"
    service_headers = _auth_headers(service_role_key)
    anon_headers = {
        **_auth_headers(anon_key),
        "Content-Type": "text/plain",
    }
    bucket_name = f"blackbox-private-write-{uuid4().hex[:10]}"
    object_path = "anon-write.txt"

    logger.info(
        "Creating private Supabase storage bucket=%s to verify anonymous write/delete are rejected",
        bucket_name,
    )

    try:
        create_bucket_response = blackbox_stack.request(
            "POST",
            f"{base_url}/bucket",
            headers=service_headers,
            json_body={
                "id": bucket_name,
                "name": bucket_name,
                "public": False,
            },
        )
        assert create_bucket_response.status_code == 200

        anon_upload_response = blackbox_stack.request(
            "POST",
            f"{base_url}/object/{bucket_name}/{object_path}",
            headers=anon_headers,
            data=b"anon should not be able to upload",
        )
        logger.info(
            "Supabase private bucket anonymous upload status=%s body=%s",
            anon_upload_response.status_code,
            anon_upload_response.text,
        )
        assert anon_upload_response.status_code in {400, 401, 403, 500}

        service_upload_response = blackbox_stack.request(
            "POST",
            f"{base_url}/object/{bucket_name}/{object_path}",
            headers={**service_headers, "Content-Type": "text/plain"},
            data=b"service upload ok",
        )
        assert service_upload_response.status_code == 200

        anon_delete_response = blackbox_stack.request(
            "DELETE",
            f"{base_url}/object/{bucket_name}/{object_path}",
            headers=_auth_headers(anon_key),
        )
        logger.info(
            "Supabase private bucket anonymous delete status=%s body=%s",
            anon_delete_response.status_code,
            anon_delete_response.text,
        )
        assert anon_delete_response.status_code in {400, 401, 403, 500}

        service_fetch_response = blackbox_stack.request(
            "GET",
            f"{base_url}/object/{bucket_name}/{object_path}",
            headers=service_headers,
        )
        assert service_fetch_response.status_code == 200
        assert service_fetch_response.text == "service upload ok"
    finally:
        blackbox_stack.request(
            "DELETE",
            f"{base_url}/object/{bucket_name}/{object_path}",
            headers=service_headers,
        )
        blackbox_stack.request(
            "DELETE",
            f"{base_url}/bucket/{bucket_name}",
            headers=service_headers,
        )


def test_supabase_private_signed_url_can_be_fetched_without_bearer_headers_but_not_reused_for_other_objects(
    blackbox_stack,
) -> None:
    service_role_key = blackbox_stack.env("SUPABASE_SERVICE_ROLE_KEY")
    base_url = "http://127.0.0.1:8000/storage/v1"
    auth_headers = _auth_headers(service_role_key)
    bucket_name = f"blackbox-signed-private-{uuid4().hex[:10]}"
    signed_object_path = "signed-only.txt"
    other_object_path = "other-object.txt"
    signed_body = f"signed-url-marker-{uuid4().hex[:12]}"

    logger.info(
        "Creating private bucket=%s to verify signed URLs work without bearer headers and stay object-scoped",
        bucket_name,
    )

    try:
        create_bucket_response = blackbox_stack.request(
            "POST",
            f"{base_url}/bucket",
            headers=auth_headers,
            json_body={
                "id": bucket_name,
                "name": bucket_name,
                "public": False,
            },
        )
        assert create_bucket_response.status_code == 200

        upload_response = blackbox_stack.request(
            "POST",
            f"{base_url}/object/{bucket_name}/{signed_object_path}",
            headers={**auth_headers, "Content-Type": "text/plain"},
            data=signed_body.encode("utf-8"),
        )
        assert upload_response.status_code == 200

        signed_url_response = blackbox_stack.request(
            "POST",
            f"{base_url}/object/sign/{bucket_name}/{signed_object_path}",
            headers=auth_headers,
            json_body={"expiresIn": 60},
        )
        assert signed_url_response.status_code == 200
        signed_url_payload = signed_url_response.json()

        anonymous_signed_fetch = blackbox_stack.request(
            "GET",
            f"{base_url}{signed_url_payload['signedURL']}",
            headers={"apikey": blackbox_stack.env("SUPABASE_ANON_KEY")},
        )
        logger.info(
            "Supabase anonymous signed fetch status=%s body=%s",
            anonymous_signed_fetch.status_code,
            anonymous_signed_fetch.text,
        )
        assert anonymous_signed_fetch.status_code == 200
        assert anonymous_signed_fetch.text == signed_body

        tampered_signed_fetch = blackbox_stack.request(
            "GET",
            f"{base_url}{signed_url_payload['signedURL'].replace(signed_object_path, other_object_path)}",
            headers={"apikey": blackbox_stack.env("SUPABASE_ANON_KEY")},
        )
        logger.info(
            "Supabase tampered signed fetch status=%s body=%s",
            tampered_signed_fetch.status_code,
            tampered_signed_fetch.text,
        )
        assert tampered_signed_fetch.status_code in {400, 401, 403, 404}
    finally:
        blackbox_stack.request(
            "DELETE",
            f"{base_url}/object/{bucket_name}/{signed_object_path}",
            headers=auth_headers,
        )
        blackbox_stack.request(
            "DELETE",
            f"{base_url}/bucket/{bucket_name}",
            headers=auth_headers,
        )


def test_supabase_rls_rejects_anon_access_and_cross_owner_insert_forgery(blackbox_stack) -> None:
    owner_email = f"blackbox-supabase-owner-{uuid4().hex[:10]}@example.com"
    attacker_email = f"blackbox-supabase-attacker-{uuid4().hex[:10]}@example.com"
    owner_signup = _signup_user(blackbox_stack, email=owner_email)
    attacker_signup = _signup_user(blackbox_stack, email=attacker_email)
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")

    with _temporary_rls_table(blackbox_stack) as table_name:
        _wait_for_postgrest_table_visibility(
            blackbox_stack,
            table_name=table_name,
            bearer_token=owner_signup["access_token"],
        )

        anon_insert_response = blackbox_stack.request(
            "POST",
            f"http://127.0.0.1:8000/rest/v1/{table_name}",
            headers=_rest_headers(apikey=anon_key, bearer_token=anon_key),
            json_body={"title": "anon-should-not-pass"},
        )
        logger.info(
            "Supabase anon insert against authenticated-only RLS table=%s status=%s body=%s",
            table_name,
            anon_insert_response.status_code,
            anon_insert_response.text,
        )
        assert anon_insert_response.status_code in {400, 401, 403}

        forged_insert_response = blackbox_stack.request(
            "POST",
            f"http://127.0.0.1:8000/rest/v1/{table_name}",
            headers=_rest_headers(apikey=anon_key, bearer_token=attacker_signup["access_token"]),
            json_body={
                "title": "forged-owner-id-attempt",
                "owner_id": owner_signup["user"]["id"],
            },
        )
        logger.info(
            "Supabase forged owner insert table=%s attacker_id=%s forged_owner_id=%s status=%s body=%s",
            table_name,
            attacker_signup["user"]["id"],
            owner_signup["user"]["id"],
            forged_insert_response.status_code,
            forged_insert_response.text,
        )
        assert forged_insert_response.status_code in {400, 401, 403}

        owner_insert_response = _wait_for_postgrest_insert(
            blackbox_stack,
            table_name=table_name,
            access_token=owner_signup["access_token"],
            title="owner-valid-row",
        )
        created_row = owner_insert_response.json()[0]
        assert created_row["owner_id"] == owner_signup["user"]["id"]


def test_supabase_service_role_can_bypass_rls_for_postgrest_reads_and_updates(blackbox_stack) -> None:
    first_email = f"blackbox-supabase-service-role-{uuid4().hex[:10]}@example.com"
    first_signup = _signup_user(blackbox_stack, email=first_email)
    first_access_token = first_signup["access_token"]
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")
    service_role_key = blackbox_stack.env("SUPABASE_SERVICE_ROLE_KEY")

    with _temporary_rls_table(blackbox_stack) as table_name:
        create_response = _wait_for_postgrest_insert(
            blackbox_stack,
            table_name=table_name,
            access_token=first_access_token,
            title="owner-visible-row",
        )
        created_row = create_response.json()[0]
        row_id = created_row["id"]
        logger.info(
            "Created RLS row for service-role bypass probing table=%s row_id=%s owner_id=%s",
            table_name,
            row_id,
            created_row["owner_id"],
        )

        logger.info(
            "Granting SQL privileges on table=%s to service_role so the service-role JWT can exercise "
            "its expected RLS bypass semantics through PostgREST",
            table_name,
        )
        _psql_admin(
            blackbox_stack.env_values,
            db_name="supabase",
            sql=f"""
GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL ON TABLE public.{table_name} TO service_role;
NOTIFY pgrst, 'reload schema';
""",
        )

        service_read_response = blackbox_stack.request(
            "GET",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?select=*&id=eq.{row_id}",
            headers=_rest_headers(apikey=service_role_key, bearer_token=service_role_key),
        )
        logger.info(
            "Supabase service-role read through RLS table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            service_read_response.status_code,
            service_read_response.text,
        )
        assert service_read_response.status_code == 200
        assert service_read_response.json()[0]["id"] == row_id
        assert service_read_response.json()[0]["title"] == "owner-visible-row"

        service_update_response = blackbox_stack.request(
            "PATCH",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?id=eq.{row_id}",
            headers=_rest_headers(apikey=service_role_key, bearer_token=service_role_key),
            json_body={"title": "updated-by-service-role", "done": True},
        )
        logger.info(
            "Supabase service-role update through RLS table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            service_update_response.status_code,
            service_update_response.text,
        )
        assert service_update_response.status_code == 200
        assert service_update_response.json()[0]["title"] == "updated-by-service-role"
        assert service_update_response.json()[0]["done"] is True

        owner_read_response = blackbox_stack.request(
            "GET",
            f"http://127.0.0.1:8000/rest/v1/{table_name}?select=*&id=eq.{row_id}",
            headers=_rest_headers(apikey=anon_key, bearer_token=first_access_token),
        )
        logger.info(
            "Supabase owner reread after service-role update table=%s row_id=%s status=%s payload=%s",
            table_name,
            row_id,
            owner_read_response.status_code,
            owner_read_response.text,
        )
        assert owner_read_response.status_code == 200
        assert owner_read_response.json()[0]["title"] == "updated-by-service-role"
        assert owner_read_response.json()[0]["done"] is True


def test_supabase_pg_meta_tables_are_reachable_with_service_role(blackbox_stack) -> None:
    service_role_key = blackbox_stack.env("SUPABASE_SERVICE_ROLE_KEY")
    logger.info("Reading Supabase pg-meta tables catalog through Kong with the configured service-role JWT")

    response = blackbox_stack.request(
        "GET",
        "http://127.0.0.1:8000/pg/tables",
        headers=_auth_headers(service_role_key),
    )
    payload = response.json()
    logger.info(
        "Supabase pg-meta returned status=%s table_count=%s sample_tables=%s",
        response.status_code,
        len(payload),
        [(item["schema"], item["name"]) for item in payload[:8]],
    )

    assert response.status_code == 200
    assert any(item["schema"] == "_realtime" and item["name"] == "tenants" for item in payload)
    assert any(item["schema"] == "storage" and item["name"] == "buckets" for item in payload)
    assert any(item["schema"] == "storage" and item["name"] == "objects" for item in payload)


def test_supabase_realtime_can_subscribe_and_receive_insert_events(blackbox_stack) -> None:
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")

    with _temporary_realtime_table(blackbox_stack) as table_name:
        topic = f"realtime:public:{table_name}"
        websocket_url = f"ws://realtime-dev/socket/websocket?apikey={anon_key}&vsn=1.0.0"
        container_ip = _supabase_realtime_container_ip()
        inserted_title = f"realtime-title-{uuid4().hex[:8]}"
        logger.info(
            "Opening Supabase realtime websocket topic=%s container_ip=%s url=%s and then "
            "inserting title=%s",
            topic,
            container_ip,
            websocket_url,
            inserted_title,
        )

        realtime_socket = socket.create_connection((container_ip, 4000), timeout=10)
        with connect(websocket_url, sock=realtime_socket, open_timeout=20) as websocket:
            websocket.send(
                json.dumps(
                    {
                        "topic": topic,
                        "event": "phx_join",
                        "payload": {
                            "config": {
                                "broadcast": {"self": False},
                                "presence": {"key": ""},
                                "postgres_changes": [
                                    {
                                        "event": "INSERT",
                                        "schema": "public",
                                        "table": table_name,
                                    }
                                ],
                                "private": False,
                            }
                        },
                        "ref": "1",
                    }
                )
            )
            join_payload = _wait_for_realtime_message(
                websocket,
                topic=topic,
                timeout_seconds=20.0,
                accepted_events={"phx_reply"},
            )
            assert join_payload["event"] == "phx_reply"
            assert join_payload["payload"]["status"] == "ok"

            system_payload = _wait_for_realtime_message(
                websocket,
                topic=topic,
                timeout_seconds=20.0,
                accepted_events={"system"},
            )
            assert system_payload["event"] == "system"
            assert system_payload["payload"]["status"] == "ok"
            assert system_payload["payload"]["message"] == "Subscribed to PostgreSQL"

            insert_response = _wait_for_postgrest_insert(
                blackbox_stack,
                table_name=table_name,
                access_token=anon_key,
                title=inserted_title,
                timeout_seconds=15.0,
            )
            logger.info(
                "Supabase realtime source insert table=%s status=%s payload=%s",
                table_name,
                insert_response.status_code,
                insert_response.text,
            )
            assert insert_response.status_code == 201

            deadline = time.time() + 30.0
            latest_payload: dict = {}
            while time.time() < deadline:
                latest_payload = json.loads(websocket.recv(timeout=10.0))
                logger.info("Supabase realtime received post-insert payload=%s", latest_payload)
                if inserted_title in json.dumps(latest_payload):
                    break
            else:
                raise AssertionError(
                    f"Supabase realtime never emitted the inserted row title={inserted_title}; "
                    f"latest_payload={latest_payload}"
                )

            assert latest_payload["event"] in {"postgres_changes", "INSERT"}
            assert inserted_title in json.dumps(latest_payload)


def test_supabase_realtime_can_receive_update_and_delete_events_for_the_same_row(
    blackbox_stack,
) -> None:
    anon_key = blackbox_stack.env("SUPABASE_ANON_KEY")

    with _temporary_realtime_table(blackbox_stack) as table_name:
        topic = f"realtime:public:{table_name}"
        websocket_url = f"ws://realtime-dev/socket/websocket?apikey={anon_key}&vsn=1.0.0"
        container_ip = _supabase_realtime_container_ip()
        row_id = str(uuid4())
        initial_title = f"realtime-initial-{uuid4().hex[:8]}"
        updated_title = f"realtime-updated-{uuid4().hex[:8]}"

        logger.info(
            "Seeding realtime row table=%s row_id=%s initial_title=%s before listening for update/delete events",
            table_name,
            row_id,
            initial_title,
        )
        _psql_admin(
            blackbox_stack.env_values,
            db_name="supabase",
            sql=f"""
INSERT INTO public.{table_name} (id, title)
VALUES ('{row_id}', '{initial_title}');
""",
        )

        realtime_socket = socket.create_connection((container_ip, 4000), timeout=10)
        with connect(websocket_url, sock=realtime_socket, open_timeout=20) as websocket:
            websocket.send(
                json.dumps(
                    {
                        "topic": topic,
                        "event": "phx_join",
                        "payload": {
                            "config": {
                                "broadcast": {"self": False},
                                "presence": {"key": ""},
                                "postgres_changes": [
                                    {
                                        "event": "UPDATE",
                                        "schema": "public",
                                        "table": table_name,
                                    },
                                    {
                                        "event": "DELETE",
                                        "schema": "public",
                                        "table": table_name,
                                    },
                                ],
                                "private": False,
                            }
                        },
                        "ref": "1",
                    }
                )
            )
            join_payload = _wait_for_realtime_message(
                websocket,
                topic=topic,
                timeout_seconds=20.0,
                accepted_events={"phx_reply"},
            )
            assert join_payload["event"] == "phx_reply"
            assert join_payload["payload"]["status"] == "ok"

            system_payload = _wait_for_realtime_message(
                websocket,
                topic=topic,
                timeout_seconds=20.0,
                accepted_events={"system"},
            )
            assert system_payload["event"] == "system"
            assert system_payload["payload"]["status"] == "ok"

            logger.info(
                "Applying realtime UPDATE then DELETE table=%s row_id=%s updated_title=%s",
                table_name,
                row_id,
                updated_title,
            )
            _psql_admin(
                blackbox_stack.env_values,
                db_name="supabase",
                sql=f"""
UPDATE public.{table_name}
SET title = '{updated_title}'
WHERE id = '{row_id}';
""",
            )

            deadline = time.time() + 30.0
            latest_update_payload: dict = {}
            while time.time() < deadline:
                latest_update_payload = json.loads(websocket.recv(timeout=10.0))
                logger.info("Supabase realtime received post-update payload=%s", latest_update_payload)
                if (
                    latest_update_payload.get("event") in {"postgres_changes", "UPDATE"}
                    and row_id in json.dumps(latest_update_payload)
                    and updated_title in json.dumps(latest_update_payload)
                ):
                    break
            else:
                raise AssertionError(
                    f"Supabase realtime never emitted UPDATE for row_id={row_id}; latest={latest_update_payload}"
                )

            _psql_admin(
                blackbox_stack.env_values,
                db_name="supabase",
                sql=f"""
DELETE FROM public.{table_name}
WHERE id = '{row_id}';
""",
            )

            deadline = time.time() + 30.0
            latest_delete_payload: dict = {}
            while time.time() < deadline:
                latest_delete_payload = json.loads(websocket.recv(timeout=10.0))
                logger.info("Supabase realtime received post-delete payload=%s", latest_delete_payload)
                payload_json = json.dumps(latest_delete_payload)
                if (
                    latest_delete_payload.get("event") in {"postgres_changes", "DELETE"}
                    and row_id in payload_json
                    and updated_title in payload_json
                ):
                    break
            else:
                raise AssertionError(
                    f"Supabase realtime never emitted DELETE for row_id={row_id}; latest={latest_delete_payload}"
                )

            assert latest_update_payload["event"] in {"postgres_changes", "UPDATE"}
            assert latest_delete_payload["event"] in {"postgres_changes", "DELETE"}
