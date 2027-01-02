"""Optional request IDs and structured access logs for the HTTP API.

Access logging is opt-in through ``TRACECARBON_ACCESS_LOG`` (or the ``access_log_mode``
argument of :func:`tracecarbon.api.create_app`) and accepts ``off`` (the default),
``text`` or ``json``. One line is emitted per request to the ``tracecarbon.access``
logger at INFO; the line records method, path, status, duration, client host and request
id. Query strings, headers, bodies and tokens are never logged.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import uuid

REQUEST_ID_HEADER = "X-Request-ID"
ACCESS_LOG_ENV_VAR = "TRACECARBON_ACCESS_LOG"
ACCESS_LOG_MODES = ("off", "text", "json")
ACCESS_LOGGER_NAME = "tracecarbon.access"

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_MAX_LOGGED_PATH = 512


class AccessLogConfigurationError(ValueError):
    """Raised when ``TRACECARBON_ACCESS_LOG`` has an unsupported value."""


def resolve_access_log_mode(value: str | None = None) -> str:
    """Return ``off``, ``text`` or ``json`` from an explicit value or the environment."""

    raw = os.environ.get(ACCESS_LOG_ENV_VAR) if value is None else value
    if raw is None or raw.strip() == "":
        return "off"
    mode = raw.strip().lower()
    if mode not in ACCESS_LOG_MODES:
        raise AccessLogConfigurationError(
            f"{ACCESS_LOG_ENV_VAR} must be one of off, text or json; got {raw!r}"
        )
    return mode


def resolve_request_id(header_value: str | None) -> str:
    """Reuse a safe inbound ``X-Request-ID`` or mint a random one.

    Unsafe characters are rejected rather than rewritten so a caller cannot inject
    newlines or other content into logs or response headers.
    """

    if header_value is not None:
        candidate = header_value.strip()
        if _SAFE_REQUEST_ID_RE.fullmatch(candidate):
            return candidate
    return uuid.uuid4().hex


def _clean_text(value: str, limit: int = _MAX_LOGGED_PATH) -> str:
    cleaned = "".join(ch if ch.isprintable() else f"\\x{ord(ch):02x}" for ch in value)
    if len(cleaned) > limit:
        cleaned = cleaned[:limit] + "..."
    return cleaned


def format_access_line(
    mode: str,
    *,
    request_id: str,
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
    client: str | None,
) -> str:
    """Format one access-log record as text or JSON (already newline-free)."""

    record = {
        "event": "http_request",
        "request_id": request_id,
        "method": _clean_text(method, 16),
        "path": _clean_text(path),
        "status": status_code,
        "duration_ms": round(duration_ms, 2),
        "client": _clean_text(client or "-", 128),
    }
    if mode == "json":
        return json.dumps(record, separators=(",", ":"), sort_keys=True)
    return (
        f"access request_id={record['request_id']} method={record['method']} "
        f"path={record['path']} status={record['status']} "
        f"duration_ms={record['duration_ms']:.2f} client={record['client']}"
    )


def configure_access_logging() -> None:
    """Give ``tracecarbon.access`` a stderr handler for ``tracecarbon serve``."""

    logger = logging.getLogger(ACCESS_LOGGER_NAME)
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
