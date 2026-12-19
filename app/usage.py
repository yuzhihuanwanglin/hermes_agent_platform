"""Usage ledger: turn what a vendor reported into one ``usage_events`` row.

This module is the only write path for that table. Values are copied from the vendor
counters as reported; nothing here estimates a number the vendor did not send, and no
money figure is booked until the product price registry exists.
"""

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models import Task, UsageEvent
from app.observability import audit

logger = logging.getLogger(__name__)

_INPUT_KEYS = ("prompt_tokens", "input_tokens", "input")
_OUTPUT_KEYS = ("completion_tokens", "output_tokens", "output")
_TOTAL_KEYS = ("total_tokens", "total")


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < 0:
        return None
    return int(value)


def _first_count(usage: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        count = _count(usage.get(key))
        if count is not None:
            return count
    return None


def normalize_usage(usage: Any) -> dict[str, Any]:
    """Map vendor token counters onto ledger columns.

    A vendor that sends no counters is recorded as zeros with ``vendor_reported_usage``
    false, so a missing report never reads back as a free call.
    """
    if not isinstance(usage, dict):
        usage = {}
    input_tokens = _first_count(usage, _INPUT_KEYS)
    output_tokens = _first_count(usage, _OUTPUT_KEYS)
    total_tokens = _first_count(usage, _TOTAL_KEYS)
    reported = any(value is not None for value in (input_tokens, output_tokens, total_tokens))
    booked_input = input_tokens or 0
    booked_output = output_tokens or 0
    return {
        "input_tokens": booked_input,
        "output_tokens": booked_output,
        "total_tokens": total_tokens if total_tokens is not None else booked_input + booked_output,
        "vendor_reported_usage": reported,
    }


def answering_provider(
    reported_provider: Any,
    provider_attempts: list[dict[str, Any]] | None,
) -> str:
    """Name the vendor that actually answered, not the channel label of the task."""
    for attempt in reversed(provider_attempts or []):
        if not isinstance(attempt, dict) or attempt.get("outcome") != "succeeded":
            continue
        provider_id = attempt.get("provider")
        if isinstance(provider_id, str) and provider_id:
            return provider_id[:60]
    return str(reported_provider or "unknown")[:60]


def attempted_vendor_calls(provider_attempts: list[dict[str, Any]] | None) -> int:
    """Count attempts that really reached a vendor, so a skipped fallback is not billed as one."""
    return sum(
        1
        for attempt in (provider_attempts or [])
        if isinstance(attempt, dict) and attempt.get("outcome") in ("succeeded", "failed")
    )


def _insert_event(db: Session, values: dict[str, Any]) -> None:
    with db.begin_nested():
        db.add(UsageEvent(**values))


def record_usage_event(
    db: Session,
    task: Task,
    *,
    reported_provider: Any,
    model_ref: str,
    usage: Any,
    provider_attempts: list[dict[str, Any]] | None,
    duration_ms: Any,
) -> bool:
    """Book one ledger row; a failed write never fails the task it describes."""
    counters = normalize_usage(usage)
    try:
        latency = _count(duration_ms)
        _insert_event(db, {
            "tenant_id": task.tenant_id,
            "task_id": task.id,
            "product_id": None,
            "provider_name": answering_provider(reported_provider, provider_attempts),
            "model_ref": str(model_ref)[:200],
            "input_tokens": counters["input_tokens"],
            "output_tokens": counters["output_tokens"],
            "total_tokens": counters["total_tokens"],
            "vendor_reported_usage": counters["vendor_reported_usage"],
            "cost_minor_units": None,
            "latency_ms": latency if latency is not None else 0,
            "attempt_count": attempted_vendor_calls(provider_attempts),
        })
    except Exception:
        logger.exception("Could not book a usage event for task %s", task.id)
        audit(
            "usage_event_write_failed",
            task_id=task.id,
            tenant_id=task.tenant_id,
            model_ref=str(model_ref)[:200],
        )
        return False
    return True
