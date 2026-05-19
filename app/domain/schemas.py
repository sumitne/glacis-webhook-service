from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


Classification = Literal["SHIPMENT", "INVOICE", "UNCLASSIFIED"]
ShipmentState = Literal["PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED"]
InvoiceState = Literal["ISSUED", "PAID", "VOIDED", "REFUNDED"]
EntityType = Literal["shipment", "invoice", "unclassified"]
WebhookStatus = Literal["received", "processing", "processed", "duplicate", "failed"]


class NormalizedShipmentEvent(BaseModel):
    classification: Literal["SHIPMENT"] = "SHIPMENT"
    entity_key: str
    vendor_event_id: str | None = None
    canonical_state: ShipmentState
    occurred_at: datetime
    carrier: str | None = None
    container: str | None = None
    transport_doc_number: str | None = None
    port: str | None = None
    raw_summary: str


class NormalizedInvoiceEvent(BaseModel):
    classification: Literal["INVOICE"] = "INVOICE"
    entity_key: str
    vendor_event_id: str | None = None
    canonical_state: InvoiceState
    occurred_at: datetime
    amount: str | None = None
    currency: str | None = None
    doc_ref: str | None = None
    carrier: str | None = None
    line_items: list[dict[str, Any]] | None = None
    raw_summary: str


class UnclassifiedEvent(BaseModel):
    classification: Literal["UNCLASSIFIED"] = "UNCLASSIFIED"
    entity_key: str
    vendor_event_id: str | None = None
    occurred_at: datetime
    summary: str


class LlmNormalizationResult(BaseModel):
    classification: Classification
    idempotency_key: str
    entity_key: str
    shipment: NormalizedShipmentEvent | None = None
    invoice: NormalizedInvoiceEvent | None = None
    unclassified: UnclassifiedEvent | None = None


class WebhookAcceptedResponse(BaseModel):
    receipt_id: str
    status: Literal["accepted"] = "accepted"


class EntityEventView(BaseModel):
    id: str
    canonical_state: str
    occurred_at: datetime
    applied: bool
    normalized: dict[str, Any]
    created_at: datetime


class EntityView(BaseModel):
    entity_key: str
    entity_type: EntityType
    current_state: str | None
    last_occurred_at: datetime | None
    metadata: dict[str, Any]
    events: list[EntityEventView] = Field(default_factory=list)


class WebhookStatusView(BaseModel):
    receipt_id: str
    status: WebhookStatus
    payload_hash: str
    error_message: str | None = None
    created_at: datetime
    processed_at: datetime | None = None
