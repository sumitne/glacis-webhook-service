from datetime import datetime, timezone

UTC = timezone.utc

from app.domain.state_machine import should_apply_state_change


def test_shipment_advances_on_higher_rank():
    decision = should_apply_state_change(
        entity_type="shipment",
        current_state="PICKED_UP",
        current_last_occurred_at=datetime(2026, 4, 19, 11, 15, tzinfo=UTC),
        new_state="IN_TRANSIT",
        new_occurred_at=datetime(2026, 4, 21, 22, 47, tzinfo=UTC),
    )
    assert decision.applied is True
    assert decision.new_state == "IN_TRANSIT"


def test_shipment_out_of_order_does_not_downgrade():
    decision = should_apply_state_change(
        entity_type="shipment",
        current_state="IN_TRANSIT",
        current_last_occurred_at=datetime(2026, 4, 21, 22, 47, tzinfo=UTC),
        new_state="PICKED_UP",
        new_occurred_at=datetime(2026, 4, 19, 11, 15, tzinfo=UTC),
    )
    assert decision.applied is False
    assert decision.new_state == "IN_TRANSIT"


def test_shipment_terminal_blocks_lower_rank():
    decision = should_apply_state_change(
        entity_type="shipment",
        current_state="DELIVERED",
        current_last_occurred_at=datetime(2026, 4, 28, 9, 42, tzinfo=UTC),
        new_state="IN_TRANSIT",
        new_occurred_at=datetime(2026, 4, 21, 22, 47, tzinfo=UTC),
    )
    assert decision.applied is False


def test_invoice_paid_to_refunded():
    decision = should_apply_state_change(
        entity_type="invoice",
        current_state="PAID",
        current_last_occurred_at=datetime(2026, 4, 22, 18, 47, tzinfo=UTC),
        new_state="REFUNDED",
        new_occurred_at=datetime(2026, 5, 1, 10, 0, tzinfo=UTC),
    )
    assert decision.applied is True
    assert decision.new_state == "REFUNDED"


def test_invoice_issued_to_paid():
    decision = should_apply_state_change(
        entity_type="invoice",
        current_state="ISSUED",
        current_last_occurred_at=datetime(2026, 4, 15, 9, 0, tzinfo=UTC),
        new_state="PAID",
        new_occurred_at=datetime(2026, 4, 22, 18, 47, tzinfo=UTC),
    )
    assert decision.applied is True
    assert decision.new_state == "PAID"


def test_invoice_paid_blocks_issued():
    decision = should_apply_state_change(
        entity_type="invoice",
        current_state="PAID",
        current_last_occurred_at=datetime(2026, 4, 22, 18, 47, tzinfo=UTC),
        new_state="ISSUED",
        new_occurred_at=datetime(2026, 4, 15, 9, 0, tzinfo=UTC),
    )
    assert decision.applied is False
