from __future__ import annotations

import httpx

from ..config import settings


class HatchetClient:
    def __init__(self):
        self.base_url = settings.HATCHET_API_URL
        self.token = settings.HATCHET_CLIENT_TOKEN

    async def submit_workflow(self, workflow_name: str, input_data: dict) -> dict:
        """Submit a workflow to Hatchet and return the workflow run payload."""
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/api/v1/workflows/{workflow_name}/trigger",
                json={"input": input_data},
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=30.0,
            )
            response.raise_for_status()
            return response.json()

    async def get_workflow_run(self, run_id: str) -> dict:
        """Get the current Hatchet workflow run payload."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/api/v1/workflow-runs/{run_id}",
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=30.0,
            )
            response.raise_for_status()
            return response.json()
