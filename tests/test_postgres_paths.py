"""Rules that only carry weight on the engine the deployment actually runs.

Three things cannot be graded on SQLite, and the CI matrix therefore runs this file against a
pgvector PostgreSQL service after ``alembic upgrade head``:

* ``SELECT ... FOR UPDATE`` emits no locking clause there, so the admission race always looks
  serial on SQLite no matter how the code is written.
* foreign keys are not enforced unless every connection turns them on, so a cascade assertion
  passes even when the column carries no ``ON DELETE`` rule at all.
* the cosine distance operator lives in the pgvector extension; the vector branch of the memory
  code returns early on a non-PostgreSQL bind, so on SQLite it is dead code under test.

Nothing here reaches a vendor: the embedding is monkeypatched and the model call is never made.
"""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.marketplace import (
    ADMISSION_PRODUCT_KEY,
    MarketplaceError,
    open_calls_in_window,
    window_bounds,
)
from app.models import (
    Agent,
    MarketplaceSubscription,
    MemoryEntry,
    ModelProduct,
    ModelProvider,
    ProductPublication,
    QuotaPolicy,
    Task,
    Tenant,
    UsageEvent,
    utcnow,
)
from app.routes.tasks import _admit_task_call
from app.usage import record_call_usage, record_usage_event

IS_POSTGRES = settings.database_url.startswith("postgresql")
pytestmark = pytest.mark.skipif(
    not IS_POSTGRES,
    reason=(
        "these three rules are vacuous on SQLite; set DATABASE_URL to a postgresql+psycopg URL "
        "(the CI backend job's postgres leg does) to run them"
    ),
)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _seed(db: Session, *, models: list[str] | None = None) -> dict[str, str]:
    """One tenant, one enabled vendor listing one product, published and approved, uncapped."""
    tenant = Tenant(id=_uid("pgt"), name="PG leg tenant", api_key=_uid("key"), concurrency_limit=10)
    vendor_id = _uid("pgv")[:60]
    declared = models or ["pg-probe-model"]
    vendor = ModelProvider(id=vendor_id, name=vendor_id, models=list(declared), enabled=True)
    product = ModelProduct(
        provider_id=vendor_id,
        model_ref=f"{vendor_id}/{declared[0]}",
        display_name="PG probe product",
        enabled=True,
    )
    db.add_all([tenant, vendor])
    # a plain ForeignKey column gives the unit of work no ordering hint, so the vendor must be
    # in the database before the product row that points at it is flushed
    db.flush()
    db.add(product)
    db.flush()
    agent = Agent(tenant_id=tenant.id, name="PG agent", model=declared[0], model_provider=vendor_id)
    publication = ProductPublication(
        product_id=product.id, audience=ProductPublication.AUDIENCE_ALL, tenant_id=None
    )
    subscription = MarketplaceSubscription(
        tenant_id=tenant.id,
        product_id=product.id,
        status=MarketplaceSubscription.STATUS_APPROVED,
        decided_by="pg-leg",
        decided_at=utcnow(),
    )
    db.add_all([agent, publication, subscription])
    db.commit()
    return {
        "tenant_id": tenant.id,
        "agent_id": agent.id,
        "vendor_id": vendor_id,
        "model": declared[0],
        "product_id": product.id,
    }


def _running_call(db: Session, ids: dict[str, str]) -> Task:
    """A task row that stands for one admitted, still-in-flight call."""
    task = Task(
        tenant_id=ids["tenant_id"],
        agent_id=ids["agent_id"],
        mode="async",
        status="running",
        config_snapshot={ADMISSION_PRODUCT_KEY: ids["product_id"]},
        started_at=utcnow(),
    )
    db.add(task)
    db.commit()
    return task


def test_tenant_row_lock_admits_only_one_of_two_concurrent_calls():
    """Two simultaneous submissions against a one-call ceiling: exactly one is admitted.

    Without the locking clause both sessions read an empty window, both pass, and the ceiling is
    over-spent by one call. The barrier exists so the two attempts are genuinely concurrent rather
    than sequentially lucky.
    """
    with SessionLocal() as seed:
        ids = _seed(seed)
        seed.add(
            QuotaPolicy(
                tenant_id=ids["tenant_id"],
                product_id=ids["product_id"],
                period=QuotaPolicy.PERIOD_DAY,
                max_requests=1,
            )
        )
        seed.commit()

    outcomes: list[str] = []
    gate = threading.Barrier(2)

    def attempt() -> None:
        with SessionLocal() as db:
            tenant = db.get(Tenant, ids["tenant_id"])
            gate.wait(timeout=15)
            try:
                _admit_task_call(db, tenant, ids["vendor_id"], ids["model"])
            except HTTPException as exc:
                db.rollback()
                assert exc.status_code == 429, exc.detail
                outcomes.append("denied")
                return
            _running_call(db, ids)
            outcomes.append("admitted")

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(outcomes) == ["admitted", "denied"], outcomes
    with SessionLocal() as db:
        start, end, _label = window_bounds(QuotaPolicy.PERIOD_DAY)
        assert open_calls_in_window(
            db, tenant_id=ids["tenant_id"], product_id=ids["product_id"], start=start, end=end
        ) == 1


def test_deleting_a_tenant_cascades_every_owned_row_and_keeps_the_catalog():
    """``ON DELETE CASCADE`` is a column property, invisible on SQLite unless it is enforced.

    The ledger is tenant-owned and must go with the tenant; the product and vendor rows are
    marketplace-owned and must survive, because ``usage_events.product_id`` deliberately carries no
    foreign key and a deleted product would otherwise be pulled out from under historical rows.
    """
    with SessionLocal() as db:
        ids = _seed(db)
        task = _running_call(db, ids)
        assert record_usage_event(
            db,
            task,
            reported_provider=ids["vendor_id"],
            model_ref=f"{ids['vendor_id']}/{ids['model']}",
            usage={"prompt_tokens": 5, "completion_tokens": 7},
            provider_attempts=[{"provider": ids["vendor_id"], "outcome": "succeeded"}],
            duration_ms=12,
        )
        db.commit()
        assert db.query(UsageEvent).filter_by(task_id=task.id).count() == 1

        db.add(
            QuotaPolicy(
                tenant_id=ids["tenant_id"],
                product_id=ids["product_id"],
                period=QuotaPolicy.PERIOD_DAY,
                max_requests=2,
            )
        )
        db.add(
            MemoryEntry(
                tenant_id=ids["tenant_id"],
                agent_id=ids["agent_id"],
                scope="session",
                role="user",
                content="row that must cascade",
            )
        )
        db.commit()

        assert db.query(Tenant).filter_by(id=ids["tenant_id"]).delete()
        db.commit()

        for model, column in (
            (Agent, "tenant_id"),
            (Task, "tenant_id"),
            (UsageEvent, "tenant_id"),
            (MemoryEntry, "tenant_id"),
            (MarketplaceSubscription, "tenant_id"),
            (QuotaPolicy, "tenant_id"),
        ):
            left = db.query(func.count(model.id)).filter(getattr(model, column) == ids["tenant_id"]).scalar()
            assert left == 0, f"{model.__tablename__} kept {left} row(s) after its tenant was deleted"

        assert db.query(ModelProduct).filter_by(id=ids["product_id"]).first() is not None
        assert db.query(ModelProvider).filter_by(id=ids["vendor_id"]).first() is not None


def test_one_ledger_row_per_task_holds_against_a_redelivery():
    """What keeps one billed task to one ledger row, graded on the engine the deployment runs.

    The refusal this case observes comes from `app/usage.py`: the write point checks whether the task
    already owns a row, and a redelivery returns ``True`` without touching the figures -- a refusal is
    the wanted outcome and must not be reported to the caller as a failed write.

    The schema-level backstop (the partial unique index) is parked by the owner's 12-20 ruling, so this
    case probes ``pg_indexes`` and only grades a raw duplicate insert when that index is actually in
    the database. Once the migration is authorised, the same probe turns that leg on with no edit here.
    """
    from sqlalchemy import text

    with SessionLocal() as db:
        indexed = (
            db.execute(
                text(
                    "SELECT 1 FROM pg_indexes WHERE tablename = 'usage_events' "
                    "AND indexname = 'uq_usage_events_task'"
                )
            ).first()
            is not None
        )
        ids = _seed(db)
        task = _running_call(db, ids)
        kwargs = {
            "reported_provider": ids["vendor_id"],
            "model_ref": f"{ids['vendor_id']}/{ids['model']}",
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
            "provider_attempts": [{"provider": ids["vendor_id"], "outcome": "succeeded"}],
            "duration_ms": 9,
        }
        assert record_usage_event(db, task, **kwargs) is True
        db.commit()
        assert record_usage_event(db, task, **kwargs) is True
        db.commit()

        rows = db.query(UsageEvent).filter_by(task_id=task.id).all()
        assert len(rows) == 1, f"a redelivery booked {len(rows)} ledger rows for one task"
        assert rows[0].total_tokens == 7, rows[0].total_tokens
        assert rows[0].charged_product_id == ids["product_id"]

        if indexed:
            # With the schema rule authorised, a writer that bypasses the code guard must still be
            # refused by the database rather than left to the application's good behaviour.
            from sqlalchemy.exc import IntegrityError

            with pytest.raises(IntegrityError):
                db.execute(
                    text(
                        "INSERT INTO usage_events (id, tenant_id, task_id, provider_name, model_ref, "
                        "input_tokens, output_tokens, total_tokens, vendor_reported_usage, latency_ms, "
                        "attempt_count, created_at) VALUES ('dup-probe', :tenant, :task, 'p', 'm', 1, 1, "
                        "2, true, 1, 1, now())"
                    ),
                    {"tenant": ids["tenant_id"], "task": task.id},
                )
            db.rollback()

        other = Task(
            tenant_id=ids["tenant_id"],
            agent_id=ids["agent_id"],
            mode="async",
            status="succeeded",
            config_snapshot={},
        )
        db.add(other)
        db.commit()
        # A call with no task link is outside the rule; memory extraction books this shape.
        assert record_usage_event(
            db,
            other,
            reported_provider=ids["vendor_id"],
            model_ref=f"{ids['vendor_id']}/{ids['model']}",
            usage={},
            provider_attempts=[],
            duration_ms=None,
        ) is True
        db.commit()
        assert db.query(UsageEvent).filter_by(task_id=other.id).count() == 1


def test_semantic_search_ranks_by_stored_vector_only_on_postgres(monkeypatch):
    """The pgvector ordering path: nearest content first, and the reading says ``semantic``.

    ``_create_embedding`` is patched because it would otherwise dial a vendor from a test process.
    The three stored vectors differ in *direction*, not length: cosine distance ignores magnitude, so
    two parallel vectors tie at zero and the ranking would be decided by heap layout instead of the
    embedding column.
    """
    from app import memory as memory_module

    dims = settings.embedding_dimensions
    if dims < 2:
        pytest.skip("cosine ranking needs at least two axes to separate directions")

    def axis(value: float) -> list[float]:
        return [value, *[0.0] * (dims - 1)]

    def angled(major: float, minor: float) -> list[float]:
        return [major, minor, *[0.0] * (dims - 2)]

    monkeypatch.setattr(memory_module, "_create_embedding", lambda _text: axis(1.0))

    with SessionLocal() as db:
        ids = _seed(db)
        db.add_all(
            [
                MemoryEntry(
                    tenant_id=ids["tenant_id"],
                    agent_id=ids["agent_id"],
                    scope="long_term",
                    role="user",
                    content="exact match",
                    embedding=axis(1.0),
                ),
                MemoryEntry(
                    tenant_id=ids["tenant_id"],
                    agent_id=ids["agent_id"],
                    scope="long_term",
                    role="user",
                    content="halfway match",
                    embedding=angled(1.0, 1.0),
                ),
                MemoryEntry(
                    tenant_id=ids["tenant_id"],
                    agent_id=ids["agent_id"],
                    scope="long_term",
                    role="user",
                    content="orthogonal",
                    embedding=angled(0.0, 1.0),
                ),
            ]
        )
        db.commit()

        nearest = memory_module._nearest_long_term_memory(
            db, ids["tenant_id"], ids["agent_id"], axis(1.0)
        )
        assert nearest is not None, "the vector distance query returned nothing on PostgreSQL"
        assert nearest.content == "exact match", nearest.content

        total, entries, search_type = memory_module.search_memory_entries(
            db, ids["tenant_id"], ids["agent_id"], "long_term", "anything", 0, 3
        )
        assert search_type == "semantic", search_type
        assert total == 3, total
        assert [entry.content for entry in entries] == ["exact match", "halfway match", "orthogonal"], [
            entry.content for entry in entries
        ]
        assert entries[0].embedding is not None


def test_window_bounds_cut_calendar_intervals_and_refuse_other_periods():
    """A quota window must be a real interval that holds the moment it was cut for.

    Every reading and every refusal quotes these bounds, so a window that drifted by an hour, or a
    period string accepted without complaint, would bill calls from the previous day against today.
    """
    noon = datetime(2026, 12, 20, 4, 30, tzinfo=UTC)
    start, end, label = window_bounds(QuotaPolicy.PERIOD_DAY, noon)
    assert start <= noon.replace(tzinfo=None) < end, (start, end)
    assert end - start == timedelta(hours=24), end - start
    assert "UTC" in label, label

    month_start, month_end, _month_label = window_bounds(QuotaPolicy.PERIOD_MONTH, noon)
    assert month_start <= noon.replace(tzinfo=None) < month_end, (month_start, month_end)
    assert month_end - month_start == timedelta(days=31), month_end - month_start

    with pytest.raises(MarketplaceError) as refused:
        window_bounds("week", noon)
    assert "'week' is not a quota period" in refused.value.detail, refused.value.detail
    assert QuotaPolicy.PERIOD_DAY in refused.value.detail, refused.value.detail

def _usage_lines() -> dict[str, float]:
    """The two ``/metrics`` usage figures as rendered label set mapped to a number, for deltas.

    Read through the endpoint rather than the summing helper: that is what the api process does while a
    worker holds the booking transaction, and it grades the wiring that turns rows into lines on top of
    the sum itself.
    """
    from fastapi.testclient import TestClient

    from app.main import app

    body = TestClient(app).get("/metrics", headers={"Authorization": "Bearer change-me"}).text
    lines = {}
    for line in body.splitlines():
        if line.startswith("hermes_usage_"):
            rendered, _, value = line.rpartition(" ")
            lines[rendered] = float(value)
    return lines


def test_a_rolled_back_booking_leaves_neither_row_nor_meter_on_postgres():
    """The pairing the board is read against, graded on the engine that actually ships.

    The two ``/metrics`` figures are summed out of ``usage_events``, so the pairing only means something
    where a rollback really takes the row back. On pysqlite the driver commits a savepoint write, so the
    row outlives the rollback there and the two would read apart no matter how the code is written; this
    case grades the three shapes together -- uncommitted, rolled back, and committed -- against one tenant
    whose cells nothing else touches, and then a failover row that shows the meter groups on the product
    the admission gate charged rather than the one that answered.
    """
    with SessionLocal() as db:
        ids = _seed(db)
        product = db.get(ModelProduct, ids["product_id"])
        product.input_unit_price = 1_000_000
        product.output_unit_price = 2_000_000
        db.commit()

        labels = f'product="{ids["product_id"]}",provider="{ids["vendor_id"]}"'
        tokens_key = f"hermes_usage_tokens_total{{{labels}}}"
        cost_key = f"hermes_usage_cost_minor_units_total{{{labels}}}"
        call = {
            "tenant_id": ids["tenant_id"],
            "task_id": None,
            "reported_provider": ids["vendor_id"],
            "model_ref": f'{ids["vendor_id"]}/{ids["model"]}',
            "usage": {"prompt_tokens": 6, "completion_tokens": 4},
            "provider_attempts": [{"provider": ids["vendor_id"], "outcome": "succeeded"}],
            "duration_ms": 5,
        }
        before = _usage_lines()

        assert record_call_usage(db, **call) is True
        assert _usage_lines() == before, "the meter moved for a row that was not committed"
        db.rollback()
        assert _usage_lines() == before, "a rolled-back booking still moved the meter"
        assert db.query(UsageEvent).filter_by(tenant_id=ids["tenant_id"]).count() == 0

        assert record_call_usage(db, **call) is True
        db.commit()
        after = _usage_lines()
        assert after[tokens_key] - before.get(tokens_key, 0.0) == 10.0
        assert after[cost_key] - before.get(cost_key, 0.0) == 14.0
        rows = db.query(UsageEvent).filter_by(tenant_id=ids["tenant_id"]).all()
        assert len(rows) == 1 and rows[0].cost_minor_units == 14

        # a failover shape: this vendor answered, the gate judged a different product
        judged = _uid("pgjudged")
        assert record_call_usage(db, charged_product_id=judged, **call) is True
        db.commit()
        metered = _usage_lines()
        judged_tokens = f'hermes_usage_tokens_total{{product="{judged}",provider="{ids["vendor_id"]}"}}'
        judged_cost = (
            f'hermes_usage_cost_minor_units_total{{product="{judged}",provider="{ids["vendor_id"]}"}}'
        )
        assert metered.get(judged_tokens) == 10.0, metered
        assert metered.get(judged_cost) == 14.0, metered
        assert metered[tokens_key] == after[tokens_key], "the judged cell landed on the answering product"
        assert metered[cost_key] == after[cost_key], "the judged cell landed on the answering product"
        assert db.query(UsageEvent).filter_by(tenant_id=ids["tenant_id"]).count() == 2
