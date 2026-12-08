"""SmartTube tool for Yandex Station Max."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote_plus, urlparse

from ..executor import CommandExecutor, DEFAULT_AM_PATH
from ..registry import ToolError, ToolRegistry, ToolSpec


SMARTTUBE_PACKAGE = "org.smarttube.stable"
SMARTTUBE_ACTIVITY = "org.smarttube.stable/com.liskovsoft.smartyoutubetv2.tv.ui.main.SplashActivity"
ALLOWED_YOUTUBE_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
})


def validate_youtube_url(raw: str) -> str:
    cleaned = raw.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ToolError("only http and https YouTube URLs are allowed")
    if parsed.username is not None or parsed.password is not None:
        raise ToolError("URL credentials are not allowed")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_YOUTUBE_HOSTS:
        raise ToolError(f"host {host!r} is not an allowed YouTube domain")
    if any(ch in cleaned for ch in ("\x00", "\r", "\n")):
        raise ToolError("URL contains forbidden control characters")
    return cleaned


def build_am_command(arguments: dict[str, Any], am_path: str = DEFAULT_AM_PATH) -> tuple[list[str], str]:
    raw_url = arguments.get("url", "")
    raw_query = arguments.get("query", "")

    if raw_url is not None and not isinstance(raw_url, str):
        raise ToolError("url must be a string")
    if raw_query is not None and not isinstance(raw_query, str):
        raise ToolError("query must be a string")

    raw_url = (raw_url or "").strip()
    raw_query = (raw_query or "").strip()

    if raw_url:
        clean_url = validate_youtube_url(raw_url)
        return (
            [
                am_path,
                "start",
                "-a",
                "android.intent.action.VIEW",
                "-d",
                clean_url,
                "-n",
                SMARTTUBE_ACTIVITY,
            ],
            "open_url",
        )

    if raw_query:
        if len(raw_query) > 256 or any(ch in raw_query for ch in ("\x00", "\r", "\n")):
            raise ToolError("invalid search query")
        search_url = f"https://www.youtube.com/results?search_query={quote_plus(raw_query)}"
        return (
            [
                am_path,
                "start",
                "-a",
                "android.intent.action.VIEW",
                "-d",
                search_url,
                "-n",
                SMARTTUBE_ACTIVITY,
            ],
            "search",
        )

    return ([am_path, "start", "-n", SMARTTUBE_ACTIVITY], "launch")


def handle_open_smarttube(arguments: dict[str, Any], executor: CommandExecutor) -> dict[str, Any]:
    am_path = os.environ.get("SMARTTUBE_AM_PATH", DEFAULT_AM_PATH) or DEFAULT_AM_PATH
    argv, action = build_am_command(arguments, am_path=am_path)

    result = executor.run(argv)
    output = result.combined_output
    if result.returncode != 0:
        detail = f" ({output})" if output else ""
        raise ToolError(f"failed to open SmartTube: exit code {result.returncode}{detail}")
    if "Error:" in output or "SecurityException" in output:
        raise ToolError(f"Android am reported error: {output}")

    return {
        "ok": True,
        "action": action,
        "package": SMARTTUBE_PACKAGE,
    }


def register(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="open_smarttube",
            description=(
                "Открывает приложение SmartTube (YouTube) на телевизоре Яндекс Станции Макс. "
                "Без параметров запускает главный экран SmartTube; при передаче url открывает ролик YouTube; "
                "при передаче query открывает поиск в SmartTube."
            ),
            input_schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Опциональная ссылка YouTube (youtube.com или youtu.be) для открытия в SmartTube.",
                    },
                    "query": {
                        "type": "string",
                        "description": "Опциональный поисковый запрос для открытия поиска в SmartTube.",
                    },
                },
            },
            handler=handle_open_smarttube,
        )
    )
