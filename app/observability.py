"""Logging, structured audit trail and Prometheus metrics (all stdlib only)."""

import json
import logging
import re
import threading
import time
from collections import defaultdict

_audit_logger = logging.getLogger("hermes.audit")
_metrics_lock = threading.Lock()
_counters: dict[tuple[str, dict[str, str]], float] = defaultdict(float)

_STANDARD_RECORD_ATTRS = set(
    vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()
) | {"message", "asctime", "taskName"}


class _TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        extras = {
            key: value
            for key, value in record.__dict__.items()
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_")
        }
        if not extras:
            return base
        rendered = " ".join(f"{key}={value!r}" for key, value in sorted(extras.items()))
        return f"{base} | {rendered}"


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def _build_formatter(log_format: str) -> logging.Formatter:
    if log_format == "json":
        return _JsonFormatter()
    return _TextFormatter("%(asctime)s %(levelname)s %(name)s %(message)s")


def configure_logging(log_format: str = "text", level: str = "INFO") -> None:
    root = logging.getLogger()
    handler = logging.StreamHandler()
    handler.setFormatter(_build_formatter(log_format))
    root.handlers[:] = [handler]
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    # uvicorn installs its own handlers with propagate=False, so its access log
    # would keep the plain format even after the root logger is reconfigured.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "celery", "celery.app.trace"):
        inherited = logging.getLogger(name)
        inherited.handlers[:] = []
        inherited.propagate = True


def audit(event: str, **fields) -> None:
    _audit_logger.info(
        event,
        extra={"audit_event": event, "actor": fields.pop("actor", "system"), **fields},
    )


def incr(name: str, labels: dict[str, str] | None = None, value: float = 1) -> None:
    key = (name, tuple(sorted((labels or {}).items())))
    with _metrics_lock:
        _counters[key] += value


_PATH_GROUP = re.compile(r"^(/v1/[a-z-]+(?:/[a-z-]+)?)")


def path_group(path: str) -> str:
    match = _PATH_GROUP.match(path)
    if match:
        return match.group(1)
    first = path.strip("/").split("/")[0]
    return f"/{first}" if first else "/"


def observe_request(method: str, path: str, status_code: int, duration_seconds: float) -> None:
    labels = {"method": method, "path": path_group(path), "status": str(status_code)}
    incr("hermes_http_requests_total", labels)
    incr("hermes_http_request_seconds_sum", {**labels, "status": "all"}, duration_seconds)


def _render_labels(labels: dict[str, str]) -> str:
    return ",".join(f'{key}="{val}"' for key, val in sorted(labels.items()))


def counter_lines(name: str, samples: list[tuple[dict[str, str], int]]) -> list[str]:
    """One Prometheus counter family rendered from samples this request read elsewhere.

    The two usage figures come from the ledger rather than from ``_counters``, so the process serving
    ``/metrics`` can report bookings made by another process; every other counter stays per-process.
    """
    return [
        f"# TYPE {name} counter",
        *(f'{name}{{{_render_labels(labels)}}} {value}' for labels, value in samples),
    ]


def render_prometheus() -> str:
    with _metrics_lock:
        snapshot = list(_counters.items())
    lines = []
    emitted = set()
    for (name, labels), value in snapshot:
        if name not in emitted:
            emitted.add(name)
            lines.append(f"# TYPE {name} counter")
        lines.append(f"{name}{{{_render_labels(dict(labels))}}} {value}")
    return "\n".join(lines) + ("\n" if lines else "")


class Timer:
    __slots__ = ("_started",)

    def __init__(self) -> None:
        self._started = time.perf_counter()

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self._started
