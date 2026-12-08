"""Allow `python3 -m station_max_mcp` invocation."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
