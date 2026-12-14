# Launch Keldin's backend CLI; keep exports used by existing callers available.

from __future__ import annotations

from Backend.Core.cli import main

__all__ = ["main", "parse_json_object"]


def parse_json_object(text: str) -> dict[str, object]:
    from Backend.Core.providers import parse_json_object as parse

    return parse(text)


if __name__ == "__main__":
    raise SystemExit(main())
