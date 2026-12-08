"""Command-line interface for station-max-mcp."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Sequence

from . import __version__
from .executor import ADBExecutor, CommandExecutor, LocalExecutor, SSHExecutor
from .protocol import MCPServer
from .tools import build_default_registry
from .transports import serve_http, serve_stdio


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="station-max-mcp",
        description="Modular zero-dependency Python MCP server for Yandex Station Max.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--transport",
        choices=("stdio", "http"),
        default=os.environ.get("STATION_MCP_TRANSPORT", "stdio"),
        help="MCP transport mode: stdio (on-device) or http (Streamable HTTP)",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("STATION_MCP_HOST", "127.0.0.1"),
        help="HTTP bind address (only for --transport http)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("STATION_MCP_PORT", "8765")),
        help="HTTP bind port (only for --transport http)",
    )
    parser.add_argument(
        "--endpoint",
        default=os.environ.get("STATION_MCP_ENDPOINT", "/mcp"),
        help="HTTP MCP endpoint path (default: /mcp)",
    )
    parser.add_argument(
        "--token-env",
        default=os.environ.get("STATION_MCP_TOKEN_ENV", ""),
        help="Optional environment variable name holding HTTP Bearer token",
    )
    parser.add_argument(
        "--executor",
        choices=("local", "adb", "ssh"),
        default=os.environ.get("STATION_MCP_EXECUTOR", "local"),
        help="Command execution backend: local (on Station Max), adb, or ssh",
    )
    parser.add_argument(
        "--station-ip",
        default=os.environ.get("STATION_IP", "192.168.10.21"),
        help="Station Max IP address (only for --executor adb|ssh)",
    )
    parser.add_argument(
        "--adb-port",
        type=int,
        default=int(os.environ.get("STATION_ADB_PORT", "5555")),
        help="Station Max ADB TCP port (default: 5555)",
    )
    parser.add_argument(
        "--ssh-port",
        type=int,
        default=int(os.environ.get("STATION_SSH_PORT", "2222")),
        help="Station Max SSH port (default: 2222)",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Print registered tools as JSON and exit",
    )
    return parser


def build_executor(args: argparse.Namespace) -> CommandExecutor:
    if args.executor == "local":
        return LocalExecutor()
    if args.executor == "adb":
        return ADBExecutor(args.station_ip, adb_port=args.adb_port)
    if args.executor == "ssh":
        return SSHExecutor(args.station_ip, ssh_port=args.ssh_port)
    raise ValueError(f"Unsupported executor: {args.executor}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    registry = build_default_registry()
    if args.list_tools:
        print(json.dumps([spec.to_mcp_dict() for spec in registry.list_specs()], ensure_ascii=False, indent=2))
        return 0

    executor = build_executor(args)
    server = MCPServer(registry=registry, executor=executor)

    if args.transport == "stdio":
        serve_stdio(server)
        return 0

    bearer_token = os.environ.get(args.token_env) if args.token_env else None
    if args.token_env and not bearer_token:
        print(f"Environment variable {args.token_env!r} is not set", file=sys.stderr)
        return 2

    serve_http(
        server,
        host=args.host,
        port=args.port,
        endpoint_path=args.endpoint,
        bearer_token=bearer_token,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
