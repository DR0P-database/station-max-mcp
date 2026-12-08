"""Built-in tool registration. Add new tool modules here as the server grows."""

from __future__ import annotations

from ..registry import ToolRegistry
from . import smarttube


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    smarttube.register(registry)
    return registry
