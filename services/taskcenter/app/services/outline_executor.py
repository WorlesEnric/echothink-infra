from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx

from ..config import settings


class OutlineExecutor:
    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        public_url: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = (base_url or settings.OUTLINE_INTERNAL_URL).rstrip("/")
        self.token = token if token is not None else settings.OUTLINE_API_TOKEN
        self.public_url = (public_url or settings.OUTLINE_URL or self.base_url).rstrip("/")
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        if not self.token:
            raise RuntimeError("OUTLINE_API_TOKEN is not configured for direct Outline execution")

        parsed = urlsplit(self.public_url)
        scheme = parsed.scheme or "https"
        headers = {"Authorization": f"Bearer {self.token}"}
        if parsed.netloc:
            headers["Host"] = parsed.netloc
        headers["X-Forwarded-Proto"] = scheme
        headers["X-Forwarded-Ssl"] = "on" if scheme == "https" else "off"
        return headers

    async def _post(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/api/{endpoint}",
                json=payload,
                headers=self._headers(),
            )
            response.raise_for_status()
            return response.json()

    async def execute(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        supported_actions = {
            "documents.info",
            "documents.create",
            "documents.update",
            "documents.delete",
            "documents.archive",
            "documents.restore",
            "revisions.list",
            "revisions.info",
        }
        if action not in supported_actions:
            raise RuntimeError(f"Unsupported direct Outline action: {action}")

        request_payload = self._normalize_payload(action, payload)
        response_json = await self._post(action, request_payload)
        result = {
            "status": "completed",
            "action": action,
            "outline_response": response_json,
        }
        result.update(self._summarize_response(action, payload, request_payload, response_json))
        return result

    @staticmethod
    def _normalize_payload(action: str, payload: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(payload)

        if action == "documents.create":
            if "collectionId" not in normalized and normalized.get("collection_id"):
                normalized["collectionId"] = normalized["collection_id"]
            if "parentDocumentId" not in normalized and normalized.get("parent_document_id"):
                normalized["parentDocumentId"] = normalized["parent_document_id"]
            return normalized

        if action in {"documents.info", "documents.update", "documents.delete", "documents.archive", "documents.restore"}:
            if "id" not in normalized and normalized.get("document_id"):
                normalized["id"] = normalized["document_id"]
            if "revisionId" not in normalized and normalized.get("revision_id"):
                normalized["revisionId"] = normalized["revision_id"]
            if "collectionId" not in normalized and normalized.get("collection_id"):
                normalized["collectionId"] = normalized["collection_id"]
            return normalized

        if action == "revisions.list":
            if "documentId" not in normalized and normalized.get("document_id"):
                normalized["documentId"] = normalized["document_id"]
            return normalized

        if action == "revisions.info":
            if "id" not in normalized and normalized.get("revision_id"):
                normalized["id"] = normalized["revision_id"]

        return normalized

    @staticmethod
    def _summarize_response(
        action: str,
        original_payload: dict[str, Any],
        request_payload: dict[str, Any],
        response_json: dict[str, Any],
    ) -> dict[str, Any]:
        data = response_json.get("data") if isinstance(response_json, dict) else None

        if action == "revisions.list":
            revisions = data if isinstance(data, list) else []
            return {
                "document_id": request_payload.get("documentId") or original_payload.get("document_id"),
                "revision_count": len(revisions),
                "revision_ids": [revision.get("id") for revision in revisions if isinstance(revision, dict) and revision.get("id")],
            }

        if action == "revisions.info":
            revision = data if isinstance(data, dict) else {}
            return {
                "revision_id": revision.get("id") or request_payload.get("id") or original_payload.get("revision_id"),
                "document_id": revision.get("documentId") or revision.get("document", {}).get("id"),
            }

        document = data if isinstance(data, dict) else {}
        return {
            "document_id": document.get("id") or request_payload.get("id") or original_payload.get("document_id"),
            "revision_id": request_payload.get("revisionId") or original_payload.get("revision_id"),
        }
