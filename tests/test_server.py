"""Unit and transport tests for station-max-mcp."""

from __future__ import annotations

import io
import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from station_max_mcp.executor import CommandResult
from station_max_mcp.protocol import MCPServer
from station_max_mcp.tools import build_default_registry
from station_max_mcp.tools.smarttube import SMARTTUBE_ACTIVITY, SMARTTUBE_PACKAGE
from station_max_mcp.transports import make_http_server, serve_stdio


class RecordingExecutor:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.calls: list[list[str]] = []
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

    def run(self, argv, timeout: float = 10.0) -> CommandResult:
        self.calls.append(list(argv))
        return CommandResult(self.returncode, self.stdout, self.stderr)


class TestSmartTubeStdioMCP(unittest.TestCase):
    def _run_stdio(self, messages: list[dict], executor: RecordingExecutor) -> list[dict]:
        server = MCPServer(build_default_registry(), executor)
        in_buf = io.StringIO("\n".join(json.dumps(m) for m in messages) + "\n")
        out_buf = io.StringIO()
        serve_stdio(server, stdin=in_buf, stdout=out_buf)
        return [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]

    def test_single_tool_and_full_lifecycle(self) -> None:
        ex = RecordingExecutor(stdout=f"Starting: Intent {{ cmp={SMARTTUBE_ACTIVITY} }}\n")
        responses = self._run_stdio(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "ping"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "open_smarttube", "arguments": {}}},
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "open_smarttube", "arguments": {"url": "https://youtu.be/dQw4w9WgXcQ"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "open_smarttube", "arguments": {"query": "котики 4k"}},
                },
            ],
            ex,
        )

        self.assertEqual([r["id"] for r in responses], [1, 2, 3, 4, 5, 6])
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2025-06-18")

        tools = responses[2]["result"]["tools"]
        self.assertEqual(len(tools), 1)
        self.assertEqual(tools[0]["name"], "open_smarttube")

        self.assertEqual(ex.calls[0], ["/system/bin/am", "start", "-n", SMARTTUBE_ACTIVITY])
        self.assertEqual(
            ex.calls[1],
            [
                "/system/bin/am",
                "start",
                "-a",
                "android.intent.action.VIEW",
                "-d",
                "https://youtu.be/dQw4w9WgXcQ",
                "-n",
                SMARTTUBE_ACTIVITY,
            ],
        )
        self.assertTrue(ex.calls[2][5].startswith("https://www.youtube.com/results?search_query="))

        for resp in responses[3:]:
            self.assertFalse(resp["result"]["isError"])
            payload = json.loads(resp["result"]["content"][0]["text"])
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["package"], SMARTTUBE_PACKAGE)

    def test_rejects_non_youtube_url(self) -> None:
        ex = RecordingExecutor()
        responses = self._run_stdio(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "open_smarttube", "arguments": {"url": "https://evil.example/x"}},
                }
            ],
            ex,
        )
        self.assertEqual(len(ex.calls), 0)
        self.assertTrue(responses[0]["result"]["isError"])
        payload = json.loads(responses[0]["result"]["content"][0]["text"])
        self.assertFalse(payload["ok"])
        self.assertIn("not an allowed YouTube domain", payload["error"])

    def test_detects_android_am_error_output(self) -> None:
        ex = RecordingExecutor(returncode=0, stdout="Error: Activity class does not exist.")
        responses = self._run_stdio(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "open_smarttube", "arguments": {}},
                }
            ],
            ex,
        )
        self.assertTrue(responses[0]["result"]["isError"])


class TestStreamableHTTPTransport(unittest.TestCase):
    def test_http_initialize_list_call_and_auth(self) -> None:
        ex = RecordingExecutor(stdout="Starting: Intent")
        mcp_server = MCPServer(build_default_registry(), ex)
        httpd = make_http_server(mcp_server, host="127.0.0.1", port=0, bearer_token="secret-tok")
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            # /healthz works without auth
            with urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                health = json.loads(resp.read())
                self.assertEqual(health["tools"], ["open_smarttube"])

            # /mcp without token is rejected
            req = Request(
                f"http://127.0.0.1:{port}/mcp",
                data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            # Initialize with Bearer token
            auth_headers = {
                "Content-Type": "application/json",
                "Authorization": "Bearer secret-tok",
            }
            req_init = Request(
                f"http://127.0.0.1:{port}/mcp",
                data=json.dumps(
                    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
                ).encode(),
                headers=auth_headers,
                method="POST",
            )
            with urlopen(req_init, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                session_id = resp.headers.get("Mcp-Session-Id")
                self.assertTrue(session_id)
                data = json.loads(resp.read())
                self.assertEqual(data["result"]["serverInfo"]["name"], "station-max-mcp")

            # Call tool over Streamable HTTP
            req_call = Request(
                f"http://127.0.0.1:{port}/mcp",
                data=json.dumps(
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "open_smarttube", "arguments": {}}}
                ).encode(),
                headers={**auth_headers, "Mcp-Session-Id": session_id},
                method="POST",
            )
            with urlopen(req_call, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read())
                self.assertFalse(data["result"]["isError"])
                self.assertEqual(len(ex.calls), 1)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
