from __future__ import annotations

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("tests.clawcluster_bridge")
REQUESTS: list[dict] = []


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "ClawclusterBridge/0.1"

    def log_message(self, format: str, *args) -> None:
        logger.info("%s - %s", self.address_string(), format % args)

    def _write_json(self, status_code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._write_json(200, {"status": "ok", "received_count": len(REQUESTS)})
            return
        if self.path == "/api/v1/dispatches/latest":
            self._write_json(200, REQUESTS[-1] if REQUESTS else {})
            return
        if self.path == "/api/v1/dispatches":
            self._write_json(200, {"items": REQUESTS, "count": len(REQUESTS)})
            return
        self._write_json(404, {"detail": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/api/v1/dispatches":
            self._write_json(404, {"detail": "not_found"})
            return

        content_length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_length) if content_length else b"{}"
        payload = json.loads(raw_body.decode("utf-8") or "{}")
        REQUESTS.append(payload)
        logger.info(
            "Recorded ClawCluster bridge dispatch dispatch_id=%s task_id=%s target=%s",
            payload.get("dispatch_id"),
            payload.get("task_id"),
            payload.get("execution_family"),
        )
        self._write_json(
            200,
            {
                "status": "accepted",
                "dispatch_id": payload.get("dispatch_id"),
                "received_count": len(REQUESTS),
            },
        )


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", 8080), BridgeHandler)
    logger.info("Starting ClawCluster bridge on 0.0.0.0:8080")
    server.serve_forever()


if __name__ == "__main__":
    main()
