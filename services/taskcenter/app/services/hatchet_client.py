from __future__ import annotations

import base64
import json

import httpx

from ..config import settings
from .hatchet_auth import resolve_hatchet_client_token


class HatchetClient:
    def __init__(self):
        self.base_url = settings.HATCHET_API_URL.rstrip("/")
        self.token = resolve_hatchet_client_token()

    def _headers(self) -> dict[str, str]:
        if not self.token:
            raise RuntimeError("HATCHET_CLIENT_TOKEN is not configured")
        return {"Authorization": f"Bearer {self.token}"}

    def _tenant_id(self) -> str:
        if not self.token:
            raise RuntimeError("HATCHET_CLIENT_TOKEN is not configured")

        try:
            _, payload_segment, _ = self.token.split(".", 2)
            padded_segment = payload_segment + "=" * (-len(payload_segment) % 4)
            claims = json.loads(base64.urlsafe_b64decode(padded_segment).decode("utf-8"))
        except Exception as error:
            raise RuntimeError("HATCHET_CLIENT_TOKEN is not a valid Hatchet JWT") from error

        tenant_id = claims.get("sub") or claims.get("tenant_id") or claims.get("tenantId")
        if not tenant_id:
            raise RuntimeError("Hatchet JWT is missing the tenant identifier claim")

        return str(tenant_id)

    async def submit_workflow(self, workflow_name: str, input_data: dict) -> dict:
        """Submit a workflow to Hatchet and return the workflow run payload."""
        tenant_id = self._tenant_id()
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/api/v1/stable/tenants/{tenant_id}/workflow-runs/trigger",
                json={"workflowName": workflow_name, "input": input_data},
                headers=self._headers(),
                timeout=30.0,
            )
            response.raise_for_status()
            response_json = response.json()
            run_json = dict(response_json.get("run") or {})
            metadata_json = dict(run_json.get("metadata") or {})
            return {
                "workflow_run_id": metadata_json.get("id") or response_json.get("id"),
                "status": run_json.get("status") or response_json.get("status"),
                "details": response_json,
            }

    async def get_workflow_run(self, run_id: str) -> dict:
        """Get the current Hatchet workflow run payload."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/api/v1/stable/workflow-runs/{run_id}",
                headers=self._headers(),
                timeout=30.0,
            )
            response.raise_for_status()
            response_json = response.json()
            run_json = dict(response_json.get("run") or {})
            metadata_json = dict(run_json.get("metadata") or {})
            return {
                "id": metadata_json.get("id") or run_id,
                "status": run_json.get("status") or response_json.get("status"),
                "details": response_json,
            }
