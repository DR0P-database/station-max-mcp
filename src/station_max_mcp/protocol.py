"""Zero-dependency MCP (Model Context Protocol) JSON-RPC 2.0 server core."""

from __future__ import annotations

import json
from typing import Any

from . import SERVER_NAME, __version__
from .executor import CommandExecutor
from .registry import ToolError, ToolRegistry


SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
DEFAULT_PROTOCOL_VERSION = "2025-06-18"


class MCPServer:
    """Stateless JSON-RPC 2.0 dispatcher implementing the MCP specification."""

    def __init__(
        self,
        registry: ToolRegistry,
        executor: CommandExecutor,
        name: str = SERVER_NAME,
        version: str = __version__,
    ) -> None:
        self.registry = registry
        self.executor = executor
        self.name = name
        self.version = version

    def handle_payload(self, raw: str | bytes) -> dict[str, Any] | None:
        try:
            message = json.loads(raw)
        except Exception as exc:
            return _error_response(None, -32700, f"Parse error: {exc}")
        return self.handle_message(message)

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error_response(None, -32600, "Invalid JSON-RPC 2.0 request")

        req_id = message.get("id")
        method = message.get("method")
        params = message.get("params")
        is_notification = "id" not in message

        if not isinstance(method, str) or not method:
            if is_notification:
                return None
            return _error_response(req_id, -32600, "Missing method")

        if params is None:
            params = {}
        elif not isinstance(params, dict):
            if is_notification:
                return None
            return _error_response(req_id, -32602, "params must be a JSON object")

        if method == "notifications/initialized" or method.startswith("notifications/"):
            return None

        if method == "initialize":
            client_version = params.get("protocolVersion")
            negotiated = (
                client_version
                if isinstance(client_version, str) and client_version in SUPPORTED_PROTOCOL_VERSIONS
                else DEFAULT_PROTOCOL_VERSION
            )
            result = {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": self.name, "version": self.version},
            }
            return _ok_response(req_id, result)

        if method == "ping":
            return _ok_response(req_id, {})

        if method == "tools/list":
            tools = [spec.to_mcp_dict() for spec in self.registry.list_specs()]
            return _ok_response(req_id, {"tools": tools})

        if method == "tools/call":
            return self._handle_tool_call(req_id, params)

        if is_notification:
            return None
        return _error_response(req_id, -32601, f"Method not found: {method}")

    def _handle_tool_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            return _error_response(req_id, -32602, "Missing tool name")

        spec = self.registry.get(tool_name)
        if spec is None:
            return _error_response(req_id, -32602, f"Unknown tool: {tool_name}")

        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _error_response(req_id, -32602, "Tool arguments must be an object")

        try:
            payload = spec.handler(arguments, self.executor)
            text = json.dumps(payload, ensure_ascii=False)
            return _ok_response(
                req_id,
                {
                    "content": [{"type": "text", "text": text}],
                    "isError": False,
                },
            )
        except ToolError as exc:
            text = json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
            return _ok_response(
                req_id,
                {
                    "content": [{"type": "text", "text": text}],
                    "isError": True,
                },
            )
        except Exception as exc:
            text = json.dumps({"ok": False, "error": f"internal tool error: {exc}"}, ensure_ascii=False)
            return _ok_response(
                req_id,
                {
                    "content": [{"type": "text", "text": text}],
                    "isError": True,
                },
            )


def _ok_response(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
