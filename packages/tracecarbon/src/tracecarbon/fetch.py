"""Outbound Prometheus HTTP fetching for measurement snapshots.

Adapters stay pure and network-free. This module performs the only outbound
requests: each call queries a Prometheus-compatible ``/api/v1/query_range``
endpoint for one metric and renders the matrix result as the timestamped
Prometheus text snapshot that an existing adapter already parses.

* Kepler: one container energy counter for one explicit RAPL ``zone``
  (:func:`fetch_kepler_snapshot`).
* Scaphandre: one explicit supported host/process power or energy metric
  (:func:`fetch_scaphandre_snapshot`). Metric type (``counter`` or ``gauge``)
  is written correctly in the rendered snapshot.

Provenance (query URL, PromQL, time range and step) is returned so the importer
can store it on every observation's ``raw_reference``.

Response format verified against Prometheus ``docs/querying/api.md`` (main
branch, release v3.17.0 published 2026-12-11, checked 2026-12-29).
"""

from __future__ import annotations

import ipaddress
import json
import math
import os
import re
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPSConnection
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from .adapters.scaphandre import (
    METRIC_HOST_ENERGY,
    METRIC_HOST_POWER,
    METRIC_PROCESS_POWER,
)

DEFAULT_KEPLER_METRIC = "kepler_container_cpu_joules_total"
DEFAULT_KEPLER_ZONE = "package"
DEFAULT_SCAPHANDRE_METRIC = METRIC_HOST_POWER
SCAPHANDRE_METRIC_TYPES = {
    METRIC_HOST_ENERGY: "counter",
    METRIC_HOST_POWER: "gauge",
    METRIC_PROCESS_POWER: "gauge",
}
DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_TIMEOUT_SECONDS = 60.0
DEFAULT_MAX_BYTES = 25 * 1024 * 1024
FETCH_ALLOWED_HOSTS_ENV_VAR = "TRACECARBON_FETCH_ALLOWED_HOSTS"
FETCH_BLOCK_PRIVATE_ENV_VAR = "TRACECARBON_FETCH_BLOCK_PRIVATE"

_METRIC_RE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")
_LABEL_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_STEP_PART_RE = re.compile(r"(\d+(?:\.\d+)?)(ms|[smhdwy])")
_STEP_UNITS = {
    "ms": 0.001,
    "s": 1.0,
    "m": 60.0,
    "h": 3600.0,
    "d": 86400.0,
    "w": 604800.0,
    "y": 31536000.0,
}


class FetchError(ValueError):
    """Base error for the Prometheus snapshot fetcher."""


class FetchRequestError(FetchError):
    """The fetch request is invalid or produced no usable data."""


class FetchUpstreamError(FetchError):
    """The Prometheus-compatible endpoint could not be reached or answered badly."""


def _normalise_hostname(hostname: str) -> str:
    return hostname.strip().rstrip(".").lower()


@dataclass(frozen=True)
class FetchPolicy:
    """Optional target restrictions for outbound Prometheus fetches.

    Both settings are opt-in so the local-first default (fetching a Prometheus on
    ``127.0.0.1``) keeps working. They are read from the environment when no explicit
    policy is passed:

    * ``TRACECARBON_FETCH_ALLOWED_HOSTS`` - comma-separated exact hostnames. When set,
      only URLs whose host matches one of them are accepted. No wildcards or ports.
    * ``TRACECARBON_FETCH_BLOCK_PRIVATE`` - truthy (``1``/``true``/``yes``) refuses URLs
      whose host resolves to any non-global address (loopback, private, link-local,
      multicast, reserved or unspecified). Because the check resolves the host once and
      then pins the connection to the validated address, DNS rebinding between the check
      and the request does not redirect the fetch.
    """

    allowed_hosts: tuple[str, ...] = ()
    block_private: bool = False

    @classmethod
    def from_env(cls) -> FetchPolicy:
        raw_hosts = os.environ.get(FETCH_ALLOWED_HOSTS_ENV_VAR, "")
        hosts = sorted({_normalise_hostname(part) for part in raw_hosts.split(",") if part.strip()})
        flag = os.environ.get(FETCH_BLOCK_PRIVATE_ENV_VAR, "").strip().lower()
        return cls(allowed_hosts=tuple(hosts), block_private=flag in ("1", "true", "yes"))

    def check_host(self, hostname: str) -> None:
        if not self.allowed_hosts:
            return
        host = _normalise_hostname(hostname)
        if host not in self.allowed_hosts:
            allowed = ", ".join(self.allowed_hosts)
            raise FetchRequestError(
                f"url host {hostname!r} is not allowed by {FETCH_ALLOWED_HOSTS_ENV_VAR} "
                f"(allowed hosts: {allowed})"
            )


def _is_public_address(address: str) -> bool:
    """Return True only for globally routable unicast targets."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.sixtofour is not None:
            ip = ip.sixtofour
        elif ip.teredo is not None:
            return False
    return bool(ip.is_global and not ip.is_multicast)


def _resolve_addresses(hostname: str, port: int) -> list[str]:
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        return [str(literal)]
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise FetchRequestError(f"could not resolve url host {hostname!r}: {exc}") from exc
    addresses: list[str] = []
    for info in infos:
        address = str(info[4][0])
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise FetchRequestError(f"url host {hostname!r} resolved to no addresses")
    return addresses


def _enforce_fetch_policy(endpoint: str, policy: FetchPolicy) -> str | None:
    """Validate an already-normalised endpoint and return a pinned IP when needed."""
    parts = urlsplit(endpoint)
    hostname = parts.hostname
    if not hostname:  # pragma: no cover - _validate_endpoint already requires a host
        raise FetchRequestError("url must include a host")
    policy.check_host(hostname)
    if not policy.block_private:
        return None
    port = parts.port or (443 if parts.scheme == "https" else 80)
    addresses = _resolve_addresses(hostname, port)
    for address in addresses:
        if not _is_public_address(address):
            raise FetchRequestError(
                f"url host {hostname!r} resolves to non-public address {address}; "
                f"{FETCH_BLOCK_PRIVATE_ENV_VAR}=true refuses loopback, private, link-local, "
                "multicast, reserved or unspecified targets"
            )
    return addresses[0]


@dataclass(frozen=True)
class RenderedSnapshot:
    text: str
    series: int
    samples: int
    skipped_non_finite: int


@dataclass(frozen=True)
class KeplerFetchResult:
    snapshot: str
    query_url: str
    promql: str
    metric: str
    zone: str
    start: datetime
    end: datetime
    step: str
    series: int
    samples: int
    skipped_non_finite: int

    def provenance(self) -> dict[str, Any]:
        """Deterministic provenance stored in each observation's ``raw_reference.extra``."""
        return {
            "query_url": self.query_url,
            "promql": self.promql,
            "query_start": _rfc3339(self.start),
            "query_end": _rfc3339(self.end),
            "query_step": self.step,
        }

    def summary(self) -> dict[str, Any]:
        return {
            "adapter": "kepler-prometheus",
            "metric": self.metric,
            "zone": self.zone,
            **self.provenance(),
            "series": self.series,
            "samples": self.samples,
            "skipped_non_finite": self.skipped_non_finite,
        }


@dataclass(frozen=True)
class ScaphandreFetchResult:
    snapshot: str
    query_url: str
    promql: str
    metric: str
    metric_type: str
    start: datetime
    end: datetime
    step: str
    series: int
    samples: int
    skipped_non_finite: int

    def provenance(self) -> dict[str, Any]:
        """Deterministic provenance stored in each observation's ``raw_reference.extra``."""
        return {
            "query_url": self.query_url,
            "promql": self.promql,
            "query_start": _rfc3339(self.start),
            "query_end": _rfc3339(self.end),
            "query_step": self.step,
        }

    def summary(self) -> dict[str, Any]:
        return {
            "adapter": "scaphandre-prometheus",
            "metric": self.metric,
            "metric_type": self.metric_type,
            **self.provenance(),
            "series": self.series,
            "samples": self.samples,
            "skipped_non_finite": self.skipped_non_finite,
        }


def _rfc3339(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def escape_label_value(value: str) -> str:
    """Escape a Prometheus label value (and PromQL string) per the text exposition format."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def parse_step_seconds(step: str) -> float:
    """Parse a Prometheus duration (``15s``, ``1m30s``, ``500ms``) or float seconds."""
    text = step.strip()
    if not text:
        raise FetchRequestError("step is required (for example 15s or 1m)")
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        seconds = float(text)
    else:
        parts = _STEP_PART_RE.findall(text)
        if not parts or "".join(f"{num}{unit}" for num, unit in parts) != text:
            raise FetchRequestError(
                f"step must be a positive Prometheus duration (such as 15s, 1m, 1h30m) or "
                f"a number of seconds, got {step!r}"
            )
        seconds = sum(float(num) * _STEP_UNITS[unit] for num, unit in parts)
    if not math.isfinite(seconds) or seconds <= 0:
        raise FetchRequestError(f"step must be positive, got {step!r}")
    return seconds


def build_query(metric: str, zone: str) -> str:
    if not _METRIC_RE.fullmatch(metric):
        raise FetchRequestError(f"invalid Prometheus metric name {metric!r}")
    if not zone:
        raise FetchRequestError("zone is required so overlapping RAPL zones are not summed")
    return f'{metric}{{zone="{escape_label_value(zone)}"}}'


def build_scaphandre_query(metric: str) -> str:
    """Return the PromQL for one supported Scaphandre metric (no label selector)."""
    if not _METRIC_RE.fullmatch(metric):
        raise FetchRequestError(f"invalid Prometheus metric name {metric!r}")
    if metric not in SCAPHANDRE_METRIC_TYPES:
        supported = ", ".join(SCAPHANDRE_METRIC_TYPES)
        raise FetchRequestError(
            f"unsupported Scaphandre metric {metric!r}; choose one supported metric: {supported}"
        )
    return metric


def _validate_endpoint(url: str) -> str:
    text = url.strip()
    if not text:
        raise FetchRequestError("url is required (for example http://127.0.0.1:9090)")
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise FetchRequestError(f"url is not valid: {exc}") from exc
    if parts.scheme not in ("http", "https"):
        raise FetchRequestError("url must use http:// or https://")
    if not parts.hostname:
        raise FetchRequestError("url must include a host")
    if parts.username is not None or parts.password is not None:
        raise FetchRequestError(
            "url must not contain credentials; put authentication in a local reverse proxy"
        )
    if parts.query or parts.fragment:
        raise FetchRequestError("url must be the endpoint base, without a query string or fragment")
    try:
        _ = parts.port
    except ValueError as exc:
        raise FetchRequestError(f"url has an invalid port: {exc}") from exc
    path = parts.path.rstrip("/")
    if not path.endswith("/api/v1/query_range"):
        path = f"{path}/api/v1/query_range"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _validate_timeout(timeout_seconds: float) -> float:
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        raise FetchRequestError("timeout_seconds must be a number")
    timeout = float(timeout_seconds)
    if not math.isfinite(timeout) or timeout <= 0 or timeout > MAX_TIMEOUT_SECONDS:
        raise FetchRequestError(f"timeout_seconds must be between 0 and {MAX_TIMEOUT_SECONDS:g} seconds")
    return timeout


def _validate_range_request(
    *,
    url: str,
    start: datetime,
    end: datetime,
    step: str,
    timeout_seconds: float,
    max_bytes: int,
    policy: FetchPolicy,
) -> tuple[str, datetime, datetime, str, float, str | None]:
    """Validate endpoint, time range, step, timeout and size cap before any network I/O."""
    endpoint = _validate_endpoint(url)
    start_utc = _as_utc(start)
    end_utc = _as_utc(end)
    if end_utc <= start_utc:
        raise FetchRequestError("end must be later than start")
    step_text = step.strip()
    step_seconds = parse_step_seconds(step_text)
    range_seconds = (end_utc - start_utc).total_seconds()
    if step_seconds > range_seconds:
        raise FetchRequestError(
            f"step {step_text!r} ({step_seconds:g}s) is larger than the query range ({range_seconds:g}s)"
        )
    timeout = _validate_timeout(timeout_seconds)
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise FetchRequestError("max_bytes must be a positive integer")
    pinned_ip = _enforce_fetch_policy(endpoint, policy)
    return endpoint, start_utc, end_utc, step_text, timeout, pinned_ip


class _NoRedirectHandler(HTTPRedirectHandler):
    """Refuse redirects so the server cannot be bounced to another host."""

    def redirect_request(
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Request | None:
        raise FetchUpstreamError(
            f"Prometheus endpoint answered with a redirect (HTTP {code}); redirects are not followed"
        )


def _pinned_connection_class(base: type[HTTPConnection], pinned_ip: str) -> type[HTTPConnection]:
    class _PinnedConnection(base):  # type: ignore[valid-type, misc]
        def __init__(self, host: str, *args: Any, **kwargs: Any) -> None:
            super().__init__(host, *args, **kwargs)
            port = self.port

            def _create_connection(
                address: tuple[str, int],
                timeout: Any = None,
                source_address: tuple[str, int] | None = None,
            ) -> socket.socket:
                del address
                return socket.create_connection((pinned_ip, port), timeout, source_address)

            self._create_connection = _create_connection

    return _PinnedConnection


class _PinnedHTTPHandler(HTTPHandler):
    def __init__(self, pinned_ip: str) -> None:
        super().__init__()
        self._pinned_ip = pinned_ip

    def http_open(self, req: Request) -> Any:
        return self.do_open(_pinned_connection_class(HTTPConnection, self._pinned_ip), req)


class _PinnedHTTPSHandler(HTTPSHandler):
    # Defaults keep the handler usable on Python versions where HTTPSHandler.__init__
    # does not assign both attributes (observed on 3.12 in CI).
    _context: Any = None
    _check_hostname: Any = None

    def __init__(self, pinned_ip: str) -> None:
        super().__init__()
        self._pinned_ip = pinned_ip

    def https_open(self, req: Request) -> Any:
        return self.do_open(
            _pinned_connection_class(HTTPSConnection, self._pinned_ip),
            req,
            context=self._context,
            check_hostname=self._check_hostname,
        )


def _http_get_text(
    url: str,
    *,
    timeout_seconds: float,
    max_bytes: int,
    user_agent: str = "tracecarbon-kepler-fetch",
    pinned_ip: str | None = None,
) -> str:
    if pinned_ip is None:
        opener = build_opener(_NoRedirectHandler())
    else:
        # Connect to the validated address instead of resolving the hostname again, and
        # ignore proxy environment variables (a proxy would bypass the address check).
        opener = build_opener(
            ProxyHandler({}),
            _NoRedirectHandler(),
            _PinnedHTTPHandler(pinned_ip),
            _PinnedHTTPSHandler(pinned_ip),
        )
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": user_agent,
        },
        method="GET",
    )
    try:
        with opener.open(request, timeout=timeout_seconds) as response:
            length_header = response.headers.get("Content-Length")
            if length_header is not None:
                try:
                    if int(length_header) > max_bytes:
                        raise FetchUpstreamError(
                            f"Prometheus response exceeds {max_bytes} bytes (Content-Length {length_header})"
                        )
                except ValueError:
                    pass
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise FetchUpstreamError(f"Prometheus response exceeds {max_bytes} bytes")
                chunks.append(chunk)
            raw = b"".join(chunks)
    except HTTPError as exc:
        detail = ""
        try:
            detail = exc.read(2048).decode("utf-8", errors="replace").strip()
        except OSError:
            detail = ""
        if detail:
            detail = f": {detail[:300]}"
        raise FetchUpstreamError(f"Prometheus returned HTTP {exc.code}{detail}") from exc
    except URLError as exc:
        reason = exc.reason
        if isinstance(reason, TimeoutError):
            raise FetchUpstreamError(
                f"Prometheus request timed out after {timeout_seconds:g} seconds"
            ) from exc
        raise FetchUpstreamError(f"could not reach Prometheus endpoint: {reason}") from exc
    except TimeoutError as exc:
        raise FetchUpstreamError(f"Prometheus request timed out after {timeout_seconds:g} seconds") from exc
    except OSError as exc:
        raise FetchUpstreamError(f"could not reach Prometheus endpoint: {exc}") from exc
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FetchUpstreamError("Prometheus response was not valid UTF-8") from exc


def _parse_matrix_response(text: str) -> list[Any]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FetchUpstreamError(f"Prometheus response was not valid JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise FetchUpstreamError("Prometheus response JSON must be an object")
    status = payload.get("status")
    if status != "success":
        error_type = payload.get("errorType") or "unknown"
        error = payload.get("error") or "no error message"
        raise FetchUpstreamError(f"Prometheus query failed ({error_type}): {error}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise FetchUpstreamError("Prometheus response has no data object")
    result_type = data.get("resultType")
    if result_type != "matrix":
        raise FetchUpstreamError(f"expected resultType 'matrix' from query_range, got {result_type!r}")
    result = data.get("result")
    if not isinstance(result, list):
        raise FetchUpstreamError("Prometheus response data.result must be a list")
    return result


def render_prometheus_snapshot(
    metric: str,
    result: list[Any],
    *,
    header_lines: list[str] | None = None,
    metric_type: str = "counter",
) -> RenderedSnapshot:
    """Render a Prometheus matrix result as timestamped Prometheus text exposition.

    ``metric_type`` is written into the ``# TYPE`` line (``counter`` by default
    for Kepler, ``gauge`` for Scaphandre power metrics). Non-finite samples
    (NaN, +Inf, -Inf) are skipped and counted; the existing adapters skip them
    too. Malformed series raise ``FetchUpstreamError``.
    """
    if not _METRIC_RE.fullmatch(metric):
        raise FetchRequestError(f"invalid Prometheus metric name {metric!r}")
    if metric_type not in ("counter", "gauge"):
        raise FetchRequestError(f"metric_type must be 'counter' or 'gauge', got {metric_type!r}")

    series_samples: dict[tuple[tuple[str, str], ...], dict[int, str]] = {}
    skipped = 0
    for item in result:
        if not isinstance(item, dict):
            raise FetchUpstreamError("Prometheus series entry must be an object")
        raw_labels = item.get("metric", {})
        if not isinstance(raw_labels, dict):
            raise FetchUpstreamError("Prometheus series metric labels must be an object")
        labels: dict[str, str] = {}
        for name, value in raw_labels.items():
            if name == "__name__":
                continue
            if not isinstance(name, str) or not _LABEL_RE.fullmatch(name):
                raise FetchUpstreamError(f"Prometheus series has invalid label name {name!r}")
            if not isinstance(value, str):
                raise FetchUpstreamError(f"Prometheus label {name!r} value must be a string")
            labels[name] = value
        key = tuple(sorted(labels.items()))
        raw_values = item.get("values", [])
        if not isinstance(raw_values, list):
            raise FetchUpstreamError("Prometheus series values must be a list")
        bucket = series_samples.setdefault(key, {})
        for sample in raw_values:
            if not isinstance(sample, (list, tuple)) or len(sample) != 2:
                raise FetchUpstreamError("Prometheus sample must be a [timestamp, value] pair")
            ts_raw, value_raw = sample
            if isinstance(ts_raw, bool) or not isinstance(ts_raw, (int, float)):
                raise FetchUpstreamError("Prometheus sample timestamp must be a number")
            ts_seconds = float(ts_raw)
            if not math.isfinite(ts_seconds):
                raise FetchUpstreamError("Prometheus sample timestamp must be finite")
            if isinstance(value_raw, bool) or not isinstance(value_raw, (str, int, float)):
                raise FetchUpstreamError("Prometheus sample value must be a string or number")
            value_text = str(value_raw).strip()
            try:
                numeric = float(value_text)
            except ValueError as exc:
                raise FetchUpstreamError(f"Prometheus sample value {value_text!r} is not numeric") from exc
            if not math.isfinite(numeric):
                skipped += 1
                continue
            ts_ms = round(ts_seconds * 1000)
            bucket[ts_ms] = value_text

    non_empty = {key: samples for key, samples in series_samples.items() if samples}
    if not result:
        raise FetchRequestError(f"Prometheus returned no series for metric {metric!r} in the requested range")
    if not non_empty:
        raise FetchRequestError(
            f"Prometheus returned no finite samples for metric {metric!r} in the requested range"
        )

    lines: list[str] = list(header_lines or [])
    lines.append(f"# TYPE {metric} {metric_type}")
    sample_count = 0
    for key in sorted(non_empty):
        label_text = ""
        if key:
            label_text = "{" + ",".join(f'{name}="{escape_label_value(value)}"' for name, value in key) + "}"
        for ts_ms in sorted(non_empty[key]):
            lines.append(f"{metric}{label_text} {non_empty[key][ts_ms]} {ts_ms}")
            sample_count += 1

    return RenderedSnapshot(
        text="\n".join(lines) + "\n",
        series=len(non_empty),
        samples=sample_count,
        skipped_non_finite=skipped,
    )


def _run_range_query(
    *,
    endpoint: str,
    promql: str,
    start_utc: datetime,
    end_utc: datetime,
    step_text: str,
    timeout: float,
    max_bytes: int,
    metric: str,
    metric_type: str,
    user_agent: str,
    pinned_ip: str | None = None,
) -> tuple[str, RenderedSnapshot]:
    """Perform one bounded ``query_range`` request and render its snapshot."""
    start_text = _rfc3339(start_utc)
    end_text = _rfc3339(end_utc)
    params = urlencode(
        {
            "query": promql,
            "start": start_text,
            "end": end_text,
            "step": step_text,
        }
    )
    query_url = f"{endpoint}?{params}"
    response_text = _http_get_text(
        query_url,
        timeout_seconds=timeout,
        max_bytes=max_bytes,
        user_agent=user_agent,
        pinned_ip=pinned_ip,
    )
    result = _parse_matrix_response(response_text)
    header = [
        "# TraceCarbon Prometheus text snapshot",
        f"# query_url: {query_url}",
        f"# query: {promql}",
        f"# start: {start_text}",
        f"# end: {end_text}",
        f"# step: {step_text}",
    ]
    rendered = render_prometheus_snapshot(
        metric,
        result,
        header_lines=header,
        metric_type=metric_type,
    )
    return query_url, rendered


def fetch_kepler_snapshot(
    *,
    url: str,
    start: datetime,
    end: datetime,
    step: str,
    metric: str = DEFAULT_KEPLER_METRIC,
    zone: str = DEFAULT_KEPLER_ZONE,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    policy: FetchPolicy | None = None,
) -> KeplerFetchResult:
    """Query Prometheus for a Kepler counter and render a timestamped snapshot."""
    resolved_policy = policy or FetchPolicy.from_env()
    endpoint, start_utc, end_utc, step_text, timeout, pinned_ip = _validate_range_request(
        url=url,
        start=start,
        end=end,
        step=step,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        policy=resolved_policy,
    )
    promql = build_query(metric, zone)
    query_url, rendered = _run_range_query(
        endpoint=endpoint,
        promql=promql,
        start_utc=start_utc,
        end_utc=end_utc,
        step_text=step_text,
        timeout=timeout,
        max_bytes=max_bytes,
        metric=metric,
        metric_type="counter",
        user_agent="tracecarbon-kepler-fetch",
        pinned_ip=pinned_ip,
    )
    return KeplerFetchResult(
        snapshot=rendered.text,
        query_url=query_url,
        promql=promql,
        metric=metric,
        zone=zone,
        start=start_utc,
        end=end_utc,
        step=step_text,
        series=rendered.series,
        samples=rendered.samples,
        skipped_non_finite=rendered.skipped_non_finite,
    )


def fetch_scaphandre_snapshot(
    *,
    url: str,
    start: datetime,
    end: datetime,
    step: str,
    metric: str = DEFAULT_SCAPHANDRE_METRIC,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    policy: FetchPolicy | None = None,
) -> ScaphandreFetchResult:
    """Query Prometheus for one supported Scaphandre metric and render a timestamped snapshot.

    Exactly one ``query_range`` GET is made for the explicitly chosen metric.
    Scaphandre host energy is a counter; host and process power are gauges, so
    the rendered ``# TYPE`` line matches the metric.
    """
    resolved_policy = policy or FetchPolicy.from_env()
    endpoint, start_utc, end_utc, step_text, timeout, pinned_ip = _validate_range_request(
        url=url,
        start=start,
        end=end,
        step=step,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        policy=resolved_policy,
    )
    promql = build_scaphandre_query(metric)
    metric_type = SCAPHANDRE_METRIC_TYPES[metric]
    query_url, rendered = _run_range_query(
        endpoint=endpoint,
        promql=promql,
        start_utc=start_utc,
        end_utc=end_utc,
        step_text=step_text,
        timeout=timeout,
        max_bytes=max_bytes,
        metric=metric,
        metric_type=metric_type,
        user_agent="tracecarbon-scaphandre-fetch",
        pinned_ip=pinned_ip,
    )
    return ScaphandreFetchResult(
        snapshot=rendered.text,
        query_url=query_url,
        promql=promql,
        metric=metric,
        metric_type=metric_type,
        start=start_utc,
        end=end_utc,
        step=step_text,
        series=rendered.series,
        samples=rendered.samples,
        skipped_non_finite=rendered.skipped_non_finite,
    )
