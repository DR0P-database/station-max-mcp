"""MCP transports: stdio (on-device) and Streamable HTTP (LAN / remote server)."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
import sys
from typing import TextIO
import uuid

from .protocol import MCPServer


MAX_HTTP_BODY_BYTES = 1 << 20  # 1 MiB


def serve_stdio(
    server: MCPServer,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> None:
    """Serve newline-delimited JSON-RPC 2.0 MCP messages over stdio."""
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout

    for line in in_stream:
        stripped = line.strip()
        if not stripped:
            continue
        response = server.handle_payload(stripped)
        if response is not None:
            out_stream.write(json.dumps(response, ensure_ascii=False) + "\n")
            out_stream.flush()


def make_http_server(
    mcp_server: MCPServer,
    host: str = "127.0.0.1",
    port: int = 8765,
    endpoint_path: str = "/mcp",
    bearer_token: str | None = None,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer implementing MCP Streamable HTTP."""
    normalized_path = "/" + endpoint_path.strip("/")

    class MCPHTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            # Silence default stderr access logs to keep daemon logs clean.
            return

        def _check_auth(self) -> bool:
            if not bearer_token:
                return True
            auth = self.headers.get("Authorization", "")
            expected = f"Bearer {bearer_token}"
            if not secrets.compare_digest(auth, expected):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
                return False
            return True

        def _send_json(
            self,
            status: HTTPStatus,
            payload: dict[str, object],
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_empty(self, status: HTTPStatus) -> None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/healthz":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "server": mcp_server.name,
                        "version": mcp_server.version,
                        "tools": mcp_server.registry.names(),
                    },
                )
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

        def do_DELETE(self) -> None:  # noqa: N802
            if self.path != normalized_path:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            if not self._check_auth():
                return
            self._send_empty(HTTPStatus.NO_CONTENT)

        def do_POST(self) -> None:  # noqa: N802
            if self.path != normalized_path:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            if not self._check_auth():
                return

            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid Content-Length"})
                return
            if content_length <= 0 or content_length > MAX_HTTP_BODY_BYTES:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid body size"})
                return

            raw = self.rfile.read(content_length)
            try:
                message = json.loads(raw)
            except Exception as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}},
                )
                return

            response = mcp_server.handle_message(message)
            if response is None:
                self._send_empty(HTTPStatus.ACCEPTED)
                return

            extra_headers: dict[str, str] = {}
            if isinstance(message, dict) and message.get("method") == "initialize":
                extra_headers["Mcp-Session-Id"] = uuid.uuid4().hex
            else:
                session_id = self.headers.get("Mcp-Session-Id")
                if session_id:
                    extra_headers["Mcp-Session-Id"] = session_id

            self._send_json(HTTPStatus.OK, response, extra_headers=extra_headers)

    return ThreadingHTTPServer((host, port), MCPHTTPHandler)


def serve_http(
    mcp_server: MCPServer,
    host: str = "127.0.0.1",
    port: int = 8765,
    endpoint_path: str = "/mcp",
    bearer_token: str | None = None,
) -> None:
    httpd = make_http_server(
        mcp_server,
        host=host,
        port=port,
        endpoint_path=endpoint_path,
        bearer_token=bearer_token,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
