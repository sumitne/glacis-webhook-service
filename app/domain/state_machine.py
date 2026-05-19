from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

EntityType = Literal["shipment", "invoice", "unclassified"]
ShipmentState = Literal["PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED"]
InvoiceState = Literal["ISSUED", "PAID", "VOIDED", "REFUNDED"]

SHIPMENT_RANK: dict[ShipmentState, int] = {
    "PICKED_UP": 1,
    "IN_TRANSIT": 2,
    "OUT_FOR_DELIVERY": 3,
    "DELIVERED": 4,
}

INVOICE_RANK: dict[InvoiceState, int] = {
    "ISSUED": 1,
    "PAID": 2,
    "VOIDED": 3,
    "REFUNDED": 4,
}

TERMINAL_SHIPMENT: set[ShipmentState] = {"DELIVERED"}
TERMINAL_INVOICE: set[InvoiceState] = {"PAID", "VOIDED", "REFUNDED"}


@dataclass
class ApplyDecision:
    applied: bool
    new_state: str | None
    new_last_occurred_at: datetime | None
    reason: str


def state_rank(entity_type: EntityType, state: str) -> int:
    if entity_type == "shipment":
        return SHIPMENT_RANK[state]  # type: ignore[index]
    if entity_type == "invoice":
        return INVOICE_RANK[state]  # type: ignore[index]
    return 0


def is_terminal(entity_type: EntityType, state: str | None) -> bool:
    if state is None:
        return False
    if entity_type == "shipment":
        return state in TERMINAL_SHIPMENT
    if entity_type == "invoice":
        return state in TERMINAL_INVOICE
    return False


def should_apply_state_change(
    entity_type: EntityType,
    current_state: str | None,
    current_last_occurred_at: datetime | None,
    new_state: str,
    new_occurred_at: datetime,
) -> ApplyDecision:
    if entity_type == "unclassified":
        return ApplyDecision(
            applied=True,
            new_state="UNCLASSIFIED",
            new_last_occurred_at=new_occurred_at,
            reason="unclassified_always_stored",
        )

    new_rank = state_rank(entity_type, new_state)
    current_rank = state_rank(entity_type, current_state) if current_state else 0

    if current_state and is_terminal(entity_type, current_state):
        if new_rank <= current_rank:
            return ApplyDecision(
                applied=False,
                new_state=current_state,
                new_last_occurred_at=current_last_occurred_at,
                reason="terminal_state_blocks_downgrade",
            )

    if entity_type == "invoice" and current_state == "PAID" and new_state == "REFUNDED":
        return ApplyDecision(
            applied=True,
            new_state=new_state,
            new_last_occurred_at=new_occurred_at,
            reason="refund_after_paid",
        )

    if entity_type == "invoice" and current_state == "ISSUED" and new_state in ("VOIDED",):
        return ApplyDecision(
            applied=True,
            new_state=new_state,
            new_last_occurred_at=new_occurred_at,
            reason="void_from_issued",
        )

    if new_rank > current_rank:
        return ApplyDecision(
            applied=True,
            new_state=new_state,
            new_last_occurred_at=new_occurred_at,
            reason="rank_advanced",
        )

    if new_rank == current_rank:
        if current_last_occurred_at and new_occurred_at > current_last_occurred_at:
            return ApplyDecision(
                applied=True,
                new_state=new_state,
                new_last_occurred_at=new_occurred_at,
                reason="same_rank_newer_timestamp",
            )
        return ApplyDecision(
            applied=False,
            new_state=current_state,
            new_last_occurred_at=current_last_occurred_at,
            reason="same_rank_not_newer",
        )

    if current_last_occurred_at and new_occurred_at < current_last_occurred_at:
        return ApplyDecision(
            applied=False,
            new_state=current_state,
            new_last_occurred_at=current_last_occurred_at,
            reason="out_of_order_lower_rank",
        )

    return ApplyDecision(
        applied=False,
        new_state=current_state,
        new_last_occurred_at=current_last_occurred_at,
        reason="lower_rank_rejected",
    )
