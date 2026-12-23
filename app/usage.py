"""Usage ledger: turn what a vendor reported into one ``usage_events`` row.

This module is the only write path for that table. Values are copied from the vendor
counters as reported; nothing here estimates a number the vendor did not send. The money
figure is booked only for a call that maps to a priced product row, and it is frozen at the
prices of that moment so a later price change cannot rewrite the history.
"""

import logging
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.marketplace import ADMISSION_PRODUCT_KEY, cost_for_call, product_by_call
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


def _lock_call_row(db: Session, task_id: str | None) -> None:
    """Serialise writers that book the same call, on the engine the deployment runs.

    The schema-level backstop is parked by the owner's 12-20 ruling, so two workers that both reached
    this point would each read an empty pre-check and each insert a row. Locking the task row first
    makes the later one wait, then read the row the winner committed. SQLite emits no locking clause,
    so there the single database writer is what keeps the two apart, not this statement.
    """
    if task_id:
        db.query(Task.id).filter(Task.id == task_id).with_for_update().first()


def _already_booked(db: Session, task_id: str | None) -> bool:
    """Whether this task owns a ledger row already -- the only constraint conflict worth swallowing.

    The reading is logged because "already booked" is the outcome that keeps a redelivered call from
    spending the tenant's quota twice, and a reader must tell it apart from a write that failed.
    """
    if not task_id:
        return False
    booked = db.query(UsageEvent.id).filter(UsageEvent.task_id == task_id).first() is not None
    if booked:
        logger.info("Usage for call %s was already booked; the redelivery is not counted twice", task_id)
    return booked


def record_call_usage(
    db: Session,
    *,
    tenant_id: str,
    task_id: str | None,
    reported_provider: Any,
    model_ref: str,
    usage: Any,
    provider_attempts: list[dict[str, Any]] | None,
    duration_ms: Any,
    charged_product_id: Any = None,
    billable: bool = True,
) -> bool:
    """Book one ledger row for one model call; a failed write never fails the call itself.

    ``task_id`` is the row the admission gate opened for this call, so every ledger row names the
    in-flight row it replaced; ``attempt_count`` carries how many vendor dials that one call made,
    which is why a failover is still a single row.
    ``charged_product_id`` is the product the admission gate judged; without it the row has no
    attribution beyond the answering vendor, so a failover would decrement the wrong ceiling.
    ``billable=False`` books the call for the request-count ceiling without ever freezing a money
    figure: a cancelled answer stays unbilled by the owner's rule, while the dial it already spent
    stops reading as free traffic in the window.
    """
    counters = normalize_usage(usage)
    try:
        _lock_call_row(db, task_id)
        if _already_booked(db, task_id):
            return True
        latency = _count(duration_ms)
        provider_name = answering_provider(reported_provider, provider_attempts)
        product = product_by_call(db, provider_id=provider_name, model_ref=str(model_ref))
        # A vendor that reported no counters left the two token figures at zero, and a zero
        # price computed from invented usage would read back as a call that cost nothing.
        cost = (
            cost_for_call(product, counters["input_tokens"], counters["output_tokens"])
            if billable and product is not None and counters["vendor_reported_usage"]
            else None
        )
        _insert_event(db, {
            "tenant_id": tenant_id,
            "task_id": task_id,
            "product_id": product.id if product is not None else None,
            "charged_product_id": (
                charged_product_id[:36]
                if isinstance(charged_product_id, str) and charged_product_id
                else None
            ),
            "provider_name": provider_name,
            "model_ref": str(model_ref)[:200],
            "input_tokens": counters["input_tokens"],
            "output_tokens": counters["output_tokens"],
            "total_tokens": counters["total_tokens"],
            "vendor_reported_usage": counters["vendor_reported_usage"],
            "cost_minor_units": cost,
            "latency_ms": latency if latency is not None else 0,
            "attempt_count": attempted_vendor_calls(provider_attempts),
        })
    except IntegrityError:
        if not _already_booked(db, task_id):
            # A foreign key or check failure is not a redelivery. Swallowing it would report a booked
            # call that no quota window ever decremented, so the write is filed as failed instead.
            logger.exception("Could not book a usage event for call %s", task_id or model_ref)
            audit(
                "usage_event_write_failed",
                task_id=task_id,
                tenant_id=tenant_id,
                model_ref=str(model_ref)[:200],
            )
            return False
        return True
    except Exception:
        logger.exception("Could not book a usage event for call %s", task_id or model_ref)
        audit(
            "usage_event_write_failed",
            task_id=task_id,
            tenant_id=tenant_id,
            model_ref=str(model_ref)[:200],
        )
        return False
    return True


def record_usage_event(
    db: Session,
    task: Task,
    *,
    reported_provider: Any,
    model_ref: str,
    usage: Any,
    provider_attempts: list[dict[str, Any]] | None,
    duration_ms: Any,
    billable: bool = True,
) -> bool:
    """``record_call_usage`` for a call made on behalf of a task row.

    The admission snapshot is what carries the judged product, so the ledger charges the product
    the ceiling was compared against rather than whichever vendor ended up answering.
    """
    snapshot = task.config_snapshot if isinstance(task.config_snapshot, dict) else {}
    return record_call_usage(
        db,
        tenant_id=task.tenant_id,
        task_id=task.id,
        charged_product_id=snapshot.get(ADMISSION_PRODUCT_KEY),
        reported_provider=reported_provider,
        model_ref=model_ref,
        usage=usage,
        provider_attempts=provider_attempts,
        duration_ms=duration_ms,
        billable=billable,
    )
