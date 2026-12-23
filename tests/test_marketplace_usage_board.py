"""M5 board tests: what one window's ledger rows fold into, and the two routes that publish it.

The batch criterion is that every cell on the board matches a hand-written aggregate over the same
``usage_events`` rows, so each figure below is an arithmetic result typed in by hand from the seed,
never a value read back out of ``usage_overview``. The window boundaries come from
``app.marketplace.window_bounds``, the same function the admission gate meters a ceiling against;
asserting where a calendar day starts is not what this file is for, and the day-length check at the
end of the window section pins that helper's shape without deriving the seed from it.

Two clocks are in play on purpose. The aggregation tests drive ``usage_overview`` with a pinned
``now``, so a row's window membership cannot depend on the day or the host timezone of the run.
The route tests go through the live clock, because that is what an operator reads, and those
assertions only claim things that hold on any day: a row stamped "now" is in the current period,
a row ten days back is not.
"""

import logging
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.marketplace import USAGE_CELL_FIELDS, usage_overview, window_bounds
from app.models import ModelProduct, ModelProvider, Tenant, UsageEvent, utcnow
from app.security import api_key_hash

client = TestClient(app)
ADMIN = {"Authorization": "Bearer change-me"}

# A date in the middle of a month, so neither a calendar-month nor a calendar-day test can be
# moved by the host timezone: the rows below land in the same window for UTC and for UTC+8.
NOW = datetime(2026, 12, 20, 8, 0)
_DAY_START, _DAY_END, _DAY_LABEL = window_bounds("day", NOW)
_MONTH_START, _MONTH_END, _MONTH_LABEL = window_bounds("month", NOW)
IN_DAY = [_DAY_START + timedelta(minutes=minutes) for minutes in (1, 2, 3, 4)]
TEN_DAYS_BACK = NOW - timedelta(days=10)
FORTY_FIVE_DAYS_BACK = NOW - timedelta(days=45)
MODEL_REF = "board-model"


def _wire(value):
    """Datetimes as the HTTP layer renders them, so a route body and the function behind it compare."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _wire(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_wire(item) for item in value]
    return value


def _world(slug: str, *, api_key: str, tenant_name: str) -> dict:
    """One vendor, one priced product, one unpriced product, and a tenant owning nothing else."""
    db = SessionLocal()
    try:
        vendor = ModelProvider(
            id=f"m5b-{slug}-vendor", name=f"m5b {slug}", models=[MODEL_REF], api_key_encrypted=None
        )
        db.add(vendor)
        db.flush()
        priced = ModelProduct(
            id=f"m5b-{slug}-priced",
            provider_id=vendor.id,
            model_ref=MODEL_REF,
            display_name=f"Board Priced {slug}",
            input_unit_price=1,
            output_unit_price=2,
            currency="USD",
        )
        unpriced = ModelProduct(
            id=f"m5b-{slug}-unpriced",
            provider_id=vendor.id,
            model_ref="board-model-2",
            display_name=f"Board Unpriced {slug}",
            input_unit_price=None,
            output_unit_price=None,
            currency="USD",
        )
        tenant = Tenant(id=f"m5b-{slug}-tenant", name=tenant_name, api_key=api_key_hash(api_key))
        db.add_all([priced, unpriced, tenant])
        db.commit()
        return {
            "api_key": api_key,
            "vendor_id": vendor.id,
            "tenant_id": tenant.id,
            "priced_id": priced.id,
            "priced_name": priced.display_name,
            "unpriced_id": unpriced.id,
        }
    finally:
        db.close()


def _seed_rows(rows: list[dict]) -> None:
    db = SessionLocal()
    try:
        for row in rows:
            db.add(
                UsageEvent(
                    tenant_id=row["tenant_id"],
                    product_id=row.get("product_id"),
                    charged_product_id=row.get("charged"),
                    provider_name=row.get("vendor", "m5b-seed-vendor"),
                    model_ref=row.get("model_ref", MODEL_REF),
                    input_tokens=row["in"],
                    output_tokens=row["out"],
                    total_tokens=row["in"] + row["out"],
                    vendor_reported_usage=True,
                    cost_minor_units=row.get("cost"),
                    latency_ms=row["latency"],
                    attempt_count=row["attempts"],
                    created_at=row["at"],
                )
            )
        db.commit()
    finally:
        db.close()


def _cell(product_id, product_name, currency, tenant_id, tenant_name, **figures) -> dict:
    """One expected board cell: every published column named, the unlisted ones at zero."""
    cell = {name: 0 for name in USAGE_CELL_FIELDS}
    cell.update(
        {
            "product_id": product_id,
            "product_name": product_name,
            "currency": currency,
            "tenant_id": tenant_id,
            "tenant_name": tenant_name,
        }
    )
    unknown = set(figures) - set(cell)
    assert not unknown, f"not a published board column: {sorted(unknown)}"
    cell.update(figures)
    return cell


def _overview(world: dict, **kwargs) -> dict:
    db = SessionLocal()
    try:
        return usage_overview(db, tenant_id=world["tenant_id"], **kwargs)
    finally:
        db.close()


def _alpha_seed(alpha: dict, beta: dict) -> list[dict]:
    """The shared fixture rows: four in today's window, one ten days back, one 45 days back.

    Money column reads 9 for the day cell because only two of its three rows were booked a cost;
    ``fallback_attempts`` reads 2 because a single call that dialed three times is still one call.
    """
    return [
        # charged null, answered as the priced product
        {"tenant_id": alpha["tenant_id"], "product_id": alpha["priced_id"], "charged": None,
         "in": 10, "out": 5, "cost": 3, "latency": 100, "attempts": 1, "at": IN_DAY[0]},
        # three dials on one call, priced again
        {"tenant_id": alpha["tenant_id"], "product_id": alpha["priced_id"], "charged": alpha["priced_id"],
         "in": 20, "out": 10, "cost": 6, "latency": 300, "attempts": 3, "at": IN_DAY[1]},
        # charged to the priced product, answered on the unpriced one: no money booked
        {"tenant_id": alpha["tenant_id"], "product_id": alpha["unpriced_id"], "charged": alpha["priced_id"],
         "in": 1, "out": 1, "cost": None, "latency": 200, "attempts": 1, "at": IN_DAY[2]},
        # a call the gate attributed to no product at all
        {"tenant_id": alpha["tenant_id"], "product_id": None, "charged": None,
         "in": 4, "out": 4, "cost": None, "latency": 40, "attempts": 1, "at": IN_DAY[3]},
        # ten days back: outside the day window, inside the month and inside a trailing 30
        {"tenant_id": alpha["tenant_id"], "product_id": alpha["priced_id"], "charged": alpha["priced_id"],
         "in": 2, "out": 2, "cost": 1, "latency": 600, "attempts": 1, "at": TEN_DAYS_BACK},
        # 45 days back: outside the month, inside a trailing 60
        {"tenant_id": alpha["tenant_id"], "product_id": alpha["priced_id"], "charged": alpha["priced_id"],
         "in": 50, "out": 50, "cost": None, "latency": 700, "attempts": 5, "at": FORTY_FIVE_DAYS_BACK},
        # another tenant, one call with a failover and its own money figure
        {"tenant_id": beta["tenant_id"], "product_id": beta["priced_id"], "charged": beta["priced_id"],
         "in": 7, "out": 7, "cost": 5, "latency": 40, "attempts": 2, "at": IN_DAY[0]},
    ]


def test_day_window_folds_only_its_own_rows_by_hand():
    alpha = _world("alpha", api_key="m5b-alpha-key-123456", tenant_name="Alpha Board Co")
    beta = _world("beta", api_key="m5b-beta-key-123456", tenant_name="Beta Board Co")
    _seed_rows(_alpha_seed(alpha, beta))

    board = _overview(alpha, period="day", now=NOW)

    assert board["period"] == "day"
    assert board["window_start"] == _DAY_START
    assert board["window_end"] == _DAY_END
    assert board["filters"] == {"product_id": None, "tenant_id": alpha["tenant_id"]}
    assert board["cells"] == [
        _cell(alpha["priced_id"], alpha["priced_name"], "USD", alpha["tenant_id"], "Alpha Board Co",
              calls=3, input_tokens=31, output_tokens=16, total_tokens=47,
              priced_calls=2, calls_without_cost=1, cost_minor_units=9, tokens_without_cost=2,
              fallback_attempts=2, calls_with_fallback=1, answered_by_other_product=1,
              avg_latency_ms=200, p50_latency_ms=200, p95_latency_ms=300),
        # a null product key sorts ahead of a named one at an equal call count
        _cell(None, None, None, alpha["tenant_id"], "Alpha Board Co",
              calls=1, input_tokens=4, output_tokens=4, total_tokens=8,
              calls_without_cost=1, tokens_without_cost=8,
              avg_latency_ms=40, p50_latency_ms=40, p95_latency_ms=40),
    ]
    assert board["totals"] == _cell(None, None, None, None, None,
                                    calls=4, input_tokens=35, output_tokens=20, total_tokens=55,
                                    priced_calls=2, calls_without_cost=2, cost_minor_units=9,
                                    tokens_without_cost=10, fallback_attempts=2, calls_with_fallback=1,
                                    answered_by_other_product=1,
                                    avg_latency_ms=160, p50_latency_ms=100, p95_latency_ms=300)


def test_month_window_adds_the_backdated_row_and_the_trailing_window_agrees():
    alpha = _world("gamma", api_key="m5b-gamma-key-123456", tenant_name="Gamma Board Co")
    beta = _world("delta", api_key="m5b-delta-key-123456", tenant_name="Delta Board Co")
    _seed_rows(_alpha_seed(alpha, beta))

    month = _overview(alpha, period="month", now=NOW)
    assert month["period"] == "month"
    assert month["cells"] == [
        _cell(alpha["priced_id"], alpha["priced_name"], "USD", alpha["tenant_id"], "Gamma Board Co",
              calls=4, input_tokens=33, output_tokens=18, total_tokens=51,
              priced_calls=3, calls_without_cost=1, cost_minor_units=10, tokens_without_cost=2,
              fallback_attempts=2, calls_with_fallback=1, answered_by_other_product=1,
              avg_latency_ms=300, p50_latency_ms=200, p95_latency_ms=600),
        _cell(None, None, None, alpha["tenant_id"], "Gamma Board Co",
              calls=1, input_tokens=4, output_tokens=4, total_tokens=8,
              calls_without_cost=1, tokens_without_cost=8,
              avg_latency_ms=40, p50_latency_ms=40, p95_latency_ms=40),
    ]
    assert month["totals"] == _cell(None, None, None, None, None,
                                    calls=5, input_tokens=37, output_tokens=22, total_tokens=59,
                                    priced_calls=3, calls_without_cost=2, cost_minor_units=10,
                                    tokens_without_cost=10, fallback_attempts=2, calls_with_fallback=1,
                                    answered_by_other_product=1,
                                    avg_latency_ms=248, p50_latency_ms=200, p95_latency_ms=600)

    # The tenant-side half: a trailing 30 days over the same rows lands on the month's figures here,
    # while a trailing 60 also takes the 45-day row that no calendar window in this month would show.
    trailing_30 = _overview(alpha, period="day", now=NOW, rolling_days=30)
    assert trailing_30["period"] == "last_30_days"
    assert trailing_30["window_start"] == NOW - timedelta(days=30)
    assert trailing_30["window_end"] == NOW
    assert "(trailing)" in trailing_30["window_label"]
    assert trailing_30["cells"] == month["cells"]
    assert trailing_30["totals"] == month["totals"]

    trailing_60 = _overview(alpha, period="day", now=NOW, rolling_days=60)
    assert trailing_60["period"] == "last_60_days"
    assert trailing_60["cells"] == [
        _cell(alpha["priced_id"], alpha["priced_name"], "USD", alpha["tenant_id"], "Gamma Board Co",
              calls=5, input_tokens=83, output_tokens=68, total_tokens=151,
              priced_calls=3, calls_without_cost=2, cost_minor_units=10, tokens_without_cost=102,
              fallback_attempts=6, calls_with_fallback=2, answered_by_other_product=1,
              avg_latency_ms=380, p50_latency_ms=300, p95_latency_ms=700),
        _cell(None, None, None, alpha["tenant_id"], "Gamma Board Co",
              calls=1, input_tokens=4, output_tokens=4, total_tokens=8,
              calls_without_cost=1, tokens_without_cost=8,
              avg_latency_ms=40, p50_latency_ms=40, p95_latency_ms=40),
    ]
    assert trailing_60["totals"] == _cell(None, None, None, None, None,
                                          calls=6, input_tokens=87, output_tokens=72, total_tokens=159,
                                          priced_calls=3, calls_without_cost=3, cost_minor_units=10,
                                          tokens_without_cost=110, fallback_attempts=6, calls_with_fallback=2,
                                          answered_by_other_product=1,
                                          avg_latency_ms=323, p50_latency_ms=200, p95_latency_ms=700)


def test_filters_select_rows_without_rederiving_a_figure():
    alpha = _world("epsilon", api_key="m5b-epsilon-key-123456", tenant_name="Epsilon Board Co")
    beta = _world("zeta", api_key="m5b-zeta-key-123456", tenant_name="Zeta Board Co")
    _seed_rows(_alpha_seed(alpha, beta))

    day_cell = _cell(alpha["priced_id"], alpha["priced_name"], "USD", alpha["tenant_id"],
                     "Epsilon Board Co",
                     calls=3, input_tokens=31, output_tokens=16, total_tokens=47,
                     priced_calls=2, calls_without_cost=1, cost_minor_units=9, tokens_without_cost=2,
                     fallback_attempts=2, calls_with_fallback=1, answered_by_other_product=1,
                     avg_latency_ms=200, p50_latency_ms=200, p95_latency_ms=300)
    beta_cell = _cell(beta["priced_id"], beta["priced_name"], "USD", beta["tenant_id"], "Zeta Board Co",
                      calls=1, input_tokens=7, output_tokens=7, total_tokens=14,
                      priced_calls=1, cost_minor_units=5, fallback_attempts=1, calls_with_fallback=1,
                      avg_latency_ms=40, p50_latency_ms=40, p95_latency_ms=40)

    db = SessionLocal()
    try:
        by_product = usage_overview(db, period="day", now=NOW, product_id=alpha["priced_id"])
        by_tenant = usage_overview(db, period="day", now=NOW, tenant_id=beta["tenant_id"])
        by_both = usage_overview(db, period="day", now=NOW,
                                 product_id=alpha["priced_id"], tenant_id=alpha["tenant_id"])
    finally:
        db.close()

    # A product filter selects the rows charged to it, so the other tenant's cell is not in the board
    # at all; the row answered on the unpriced product stays because the key is what was charged.
    assert by_product["filters"] == {"product_id": alpha["priced_id"], "tenant_id": None}
    assert by_product["cells"] == [day_cell]
    assert by_product["totals"] == _cell(None, None, None, None, None,
                                         calls=3, input_tokens=31, output_tokens=16, total_tokens=47,
                                         priced_calls=2, calls_without_cost=1, cost_minor_units=9,
                                         tokens_without_cost=2, fallback_attempts=2, calls_with_fallback=1,
                                         answered_by_other_product=1,
                                         avg_latency_ms=200, p50_latency_ms=200, p95_latency_ms=300)
    # A tenant filter moves nothing on the cell it keeps: same columns as the unfiltered reading.
    assert by_tenant["cells"] == [beta_cell]
    assert by_tenant["totals"] == _cell(None, None, None, None, None,
                                        calls=1, input_tokens=7, output_tokens=7, total_tokens=14,
                                        priced_calls=1, cost_minor_units=5, fallback_attempts=1,
                                        calls_with_fallback=1,
                                        avg_latency_ms=40, p50_latency_ms=40, p95_latency_ms=40)
    assert by_both["cells"] == [day_cell]


def test_admin_board_route_shape_auth_and_agreement_with_the_aggregate():
    alpha = _world("eta", api_key="m5b-eta-key-123456", tenant_name="Eta Board Co")
    db = SessionLocal()
    try:
        _seed_rows([
            {"tenant_id": alpha["tenant_id"], "product_id": alpha["priced_id"],
             "charged": alpha["priced_id"], "in": 3, "out": 4, "cost": 2, "latency": 90,
             "attempts": 2, "at": utcnow()},
            {"tenant_id": alpha["tenant_id"], "product_id": None, "charged": None,
             "in": 1, "out": 1, "cost": None, "latency": 10, "attempts": 1, "at": utcnow()},
        ])
        direct = usage_overview(db, period="day", tenant_id=alpha["tenant_id"])
    finally:
        db.close()

    anonymous = client.get("/v1/admin/marketplace/usage-overview")
    assert anonymous.status_code == 401
    # An administrator route never carries a tenant key: the key simply is not the admin key.
    as_tenant = client.get("/v1/admin/marketplace/usage-overview",
                           headers={"Authorization": f"Bearer {alpha['api_key']}"})
    assert as_tenant.status_code == 401

    bad_period = client.get("/v1/admin/marketplace/usage-overview", headers=ADMIN, params={"period": "week"})
    assert bad_period.status_code == 422
    assert "use one of: day, month" in bad_period.text

    board = client.get("/v1/admin/marketplace/usage-overview", headers=ADMIN,
                       params={"tenant_id": alpha["tenant_id"]})
    assert board.status_code == 200, board.text
    assert board.json() == _wire(direct)
    # Equal call counts: the cell with no product key sorts ahead of the named one.
    assert board.json()["cells"] == [
        _cell(None, None, None, alpha["tenant_id"], "Eta Board Co",
              calls=1, input_tokens=1, output_tokens=1, total_tokens=2,
              calls_without_cost=1, tokens_without_cost=2,
              avg_latency_ms=10, p50_latency_ms=10, p95_latency_ms=10),
        _cell(alpha["priced_id"], alpha["priced_name"], "USD", alpha["tenant_id"], "Eta Board Co",
              calls=1, input_tokens=3, output_tokens=4, total_tokens=7,
              priced_calls=1, cost_minor_units=2, fallback_attempts=1, calls_with_fallback=1,
              avg_latency_ms=90, p50_latency_ms=90, p95_latency_ms=90),
    ]


def test_tenant_usage_route_reports_its_own_two_windows_and_nothing_else():
    alpha = _world("theta", api_key="m5b-theta-key-123456", tenant_name="Theta Board Co")
    beta = _world("iota", api_key="m5b-iota-key-123456", tenant_name="Iota Board Co")
    tenant_headers = {"Authorization": f"Bearer {alpha['api_key']}"}
    db = SessionLocal()
    try:
        _seed_rows([
            # Alpha: one call today, one ten days back, each with a figure no other cell carries
            {"tenant_id": alpha["tenant_id"], "product_id": alpha["priced_id"], "charged": alpha["priced_id"],
             "in": 6, "out": 4, "cost": 1, "latency": 30, "attempts": 4, "at": utcnow()},
            {"tenant_id": alpha["tenant_id"], "product_id": alpha["priced_id"], "charged": alpha["priced_id"],
             "in": 3, "out": 3, "cost": 2, "latency": 70, "attempts": 1, "at": utcnow() - timedelta(days=10)},
            {"tenant_id": beta["tenant_id"], "product_id": beta["priced_id"], "charged": beta["priced_id"],
             "in": 90, "out": 90, "cost": 9, "latency": 11, "attempts": 1, "at": utcnow()},
        ])
        admin_board = usage_overview(db, period="day", tenant_id=alpha["tenant_id"])
    finally:
        db.close()

    anonymous = client.get("/v1/marketplace/usage")
    assert anonymous.status_code == 401
    unknown = client.get("/v1/marketplace/usage", headers={"Authorization": "Bearer m5b-no-such-key"})
    assert unknown.status_code == 401

    logging.getLogger("hermes.audit").setLevel(logging.INFO)
    with _capture_audit() as records:
        as_admin = client.get("/v1/marketplace/usage", headers=ADMIN)
    assert as_admin.status_code == 403
    assert "Administrator key cannot act as a tenant key" in as_admin.text
    assert [r for r in records if getattr(r, "audit_event", "") == "admin_key_tenant_route_rejected"]

    bad_period = client.get("/v1/marketplace/usage", headers=tenant_headers, params={"period": "week"})
    assert bad_period.status_code == 422
    assert "use one of: day, month" in bad_period.text

    # A header cannot name a different tenant on this route either.
    wrong_tenant = client.get("/v1/marketplace/usage",
                             headers={**tenant_headers, "X-Tenant-Id": beta["tenant_id"]})
    assert wrong_tenant.status_code == 403

    reading = client.get("/v1/marketplace/usage", headers=tenant_headers)
    assert reading.status_code == 200, reading.text
    body = reading.json()
    assert body["tenant_id"] == alpha["tenant_id"]
    assert body["current"]["period"] == "day"
    assert body["last_30_days"]["period"] == "last_30_days"
    assert body["current"] == _wire(admin_board)

    current = body["current"]["cells"]
    assert [cell["tenant_id"] for cell in current] == [alpha["tenant_id"]]
    assert current[0] == _cell(alpha["priced_id"], alpha["priced_name"], "USD", alpha["tenant_id"],
                               "Theta Board Co",
                               calls=1, input_tokens=6, output_tokens=4, total_tokens=10,
                               priced_calls=1, cost_minor_units=1, fallback_attempts=3,
                               calls_with_fallback=1, avg_latency_ms=30, p50_latency_ms=30,
                               p95_latency_ms=30)
    assert body["current"]["totals"]["total_tokens"] == 10
    # The trailing half adds the ten-day row and still never shows the other tenant's 180 tokens.
    trailing = body["last_30_days"]
    assert trailing["cells"] == [
        _cell(alpha["priced_id"], alpha["priced_name"], "USD", alpha["tenant_id"], "Theta Board Co",
              calls=2, input_tokens=9, output_tokens=7, total_tokens=16,
              priced_calls=2, cost_minor_units=3, fallback_attempts=3, calls_with_fallback=1,
              avg_latency_ms=50, p50_latency_ms=30, p95_latency_ms=70),
    ]
    assert 180 not in {trailing["totals"]["total_tokens"], body["current"]["totals"]["total_tokens"]}
    assert beta["tenant_id"] not in {cell["tenant_id"] for cell in trailing["cells"]}


def test_a_day_window_is_one_day_and_a_month_window_is_the_holding_month():
    """The seed above is placed relative to these bounds, so their own shape is checked here by hand."""
    start, end, label = window_bounds("day", NOW)
    assert end - start == timedelta(days=1)
    assert start <= NOW < end
    # The label quotes the boundaries in the host's own clock, the bounds in UTC; the two must still
    # describe one and the same span, which is what an operator reads against a refusal.
    first_text, _, rest = label.partition(" to ")
    end_text, _, zone = rest.partition(" UTC")
    sign = -1 if zone.startswith("-") else 1
    offset = timezone(timedelta(hours=sign * int(zone[1:3]), minutes=sign * int(zone[4:6])))
    printed_start = datetime.strptime(first_text, "%Y-%m-%d %H:%M").replace(tzinfo=offset)
    printed_end = datetime.strptime(end_text, "%Y-%m-%d %H:%M").replace(tzinfo=offset)
    assert printed_start.astimezone(timezone.utc).replace(tzinfo=None) == start
    assert printed_end.astimezone(timezone.utc).replace(tzinfo=None) == end

    month_start, month_end, _ = window_bounds("month", NOW)
    assert month_start <= start < month_end
    assert timedelta(days=28) <= month_end - month_start <= timedelta(days=31)


class _capture_audit:
    """Minimal caplog stand-in for a named logger, so the audit row itself is what the test reads."""

    def __init__(self) -> None:
        self.handler = logging.Handler()
        self.records: list[logging.LogRecord] = []

    def __enter__(self):
        self.handler.emit = self.records.append  # type: ignore[method-assign]
        logging.getLogger("hermes.audit").addHandler(self.handler)
        return self.records

    def __exit__(self, *_exc) -> None:
        logging.getLogger("hermes.audit").removeHandler(self.handler)
