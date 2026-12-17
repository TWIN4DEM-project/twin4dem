"""Environment-driven configuration helpers for the TWIN4DEM Django project.

Keep settings parsing isolated from ``settings.py`` so individual helpers can
be unit tested without reloading Django's global settings module.
"""

from collections.abc import Sequence
import os
from pathlib import Path
from urllib.parse import quote

_TRUTHY_VALUES = frozenset({"1", "true", "yes", "y"})


def parse_bool_env(name: str, default: bool = False) -> bool:
    """Resolve a boolean flag from an environment variable.

    Empty or unset variables fall back to ``default``; any other value is
    considered true only when its lowercased stripped text matches ``1``,
    ``true``, ``yes``, or ``y``.

    :param name: Environment variable name to inspect.
    :param default: Value returned when ``name`` is unset or blank.
    :returns: Parsed boolean flag.
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in _TRUTHY_VALUES


def parse_csv_env(name: str, fallback: Sequence[str] = ()) -> list[str]:
    """Parse a comma-separated environment variable into trimmed strings.

    Blank entries are discarded. When the variable is unset or yields no
    non-empty items, ``fallback`` is returned as a new list.

    :param name: Environment variable name to inspect.
    :param fallback: Default items returned when no values are configured.
    :returns: Ordered list of non-empty string values.
    """
    raw = os.getenv(name, "")
    items = [x for entry in raw.split(",") if (x := entry.strip())]
    return items if items else list(fallback)


def parse_path_env(name: str, fallback: Path) -> Path:
    """Resolve a filesystem path from an environment variable.

    Empty or whitespace-only values fall back to ``fallback``.

    :param name: Environment variable name to inspect.
    :param fallback: Default path used when ``name`` is unset or blank.
    :returns: Configured :class:`pathlib.Path` or ``fallback``.
    """
    raw = os.getenv(name, "").strip()
    return Path(raw) if raw else fallback


def build_redis_url(
    host: str,
    port: int,
    password: str = "",
    db: int | None = None,
    scheme: str = "redis",
) -> str:
    """Construct a Redis connection URL with optional password authentication.

    Passwords are percent-encoded so special characters remain valid inside
    the URL authority section.

    :param host: Redis hostname or Kubernetes Service name.
    :param port: Redis TCP port.
    :param password: Optional Redis ``requirepass`` secret. Defaults to empty.
    :param db: Optional logical database index. Defaults to ``None``.
    :param scheme: URL scheme (e.g. ``redis`` or ``rediss``).
    :returns: Formatted Redis connection URL.
    """
    auth = f":{quote(password, safe='')}@" if password else ""
    suffix = f"/{db}" if db is not None else ""
    return f"{scheme}://{auth}{host}:{port}{suffix}"
