from __future__ import annotations

from typing import Any

from app.utils import payload_hash


def _vendor_event_id(payload: dict[str, Any]) -> str | None:
    for key in ("event_msg_id", "event_id", "advisory_id"):
        if payload.get(key):
            return str(payload[key])
    return None


def _transport_doc_number(payload: dict[str, Any]) -> str | None:
    transport_doc = payload.get("transport_doc")
    if isinstance(transport_doc, dict) and transport_doc.get("number"):
        return str(transport_doc["number"])
    for key in ("master_bl", "house_bl", "linked_bl"):
        if payload.get(key):
            return str(payload[key])
    return None


def _container(payload: dict[str, Any]) -> str | None:
    for key in ("container", "container_no"):
        if payload.get(key):
            return str(payload[key])
    return None


def _occurred_at_from_payload(payload: dict[str, Any]) -> str | None:
    transaction = payload.get("transaction")
    if isinstance(transaction, dict):
        for key in ("settled_at", "issued_at"):
            if transaction.get(key):
                return str(transaction[key])
    for key in (
        "milestone_at",
        "milestone_local_time",
        "issued_at",
        "expires_at",
    ):
        if payload.get(key):
            return str(payload[key])
    return None


def derive_entity_key(payload: dict[str, Any], classification: str) -> str:
    if classification == "SHIPMENT":
        doc = _transport_doc_number(payload)
        container = _container(payload)
        if doc and container:
            return f"shipment:{doc}:{container}"
        if doc:
            return f"shipment:{doc}"
        if container:
            return f"shipment:{container}"
    if classification == "INVOICE":
        doc_ref = payload.get("doc_ref")
        if doc_ref:
            return f"invoice:{doc_ref}"
    if classification == "UNCLASSIFIED":
        for key in ("advisory_id", "event_id", "event_msg_id"):
            if payload.get(key):
                return f"unclassified:{payload[key]}"
    return f"unclassified:hash:{payload_hash(payload)[:16]}"


def coerce_llm_result(data: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """Fill missing top-level and nested fields from payload heuristics."""
    result = dict(data)
    classification = result.get("classification") or "UNCLASSIFIED"

    vendor_id = _vendor_event_id(payload)
    result["idempotency_key"] = (
        result.get("idempotency_key") or vendor_id or f"hash:{payload_hash(payload)[:32]}"
    )
    result["entity_key"] = result.get("entity_key") or derive_entity_key(payload, classification)

    occurred_fallback = _occurred_at_from_payload(payload) or "1970-01-01T00:00:00Z"

    if classification == "SHIPMENT":
        shipment = dict(result.get("shipment") or {})
        shipment.setdefault("classification", "SHIPMENT")
        shipment.setdefault("entity_key", result["entity_key"])
        shipment.setdefault("vendor_event_id", shipment.get("vendor_event_id") or vendor_id)
        shipment.setdefault("occurred_at", occurred_fallback)
        shipment.setdefault(
            "raw_summary",
            shipment.get("raw_summary")
            or payload.get("milestone")
            or payload.get("milestone_text")
            or "shipment event",
        )
        shipment.setdefault("container", shipment.get("container") or _container(payload))
        shipment.setdefault(
            "transport_doc_number",
            shipment.get("transport_doc_number") or _transport_doc_number(payload),
        )
        shipment.setdefault("carrier", shipment.get("carrier") or payload.get("carrier_scac"))
        port = payload.get("port")
        if isinstance(port, dict) and not shipment.get("port"):
            shipment["port"] = port.get("code") or port.get("name")
        elif payload.get("port_of_discharge") and not shipment.get("port"):
            shipment["port"] = str(payload["port_of_discharge"])
        result["shipment"] = shipment
        result["invoice"] = None
        result["unclassified"] = None

    elif classification == "INVOICE":
        invoice = dict(result.get("invoice") or {})
        transaction = payload.get("transaction") if isinstance(payload.get("transaction"), dict) else {}
        invoice.setdefault("classification", "INVOICE")
        invoice.setdefault("entity_key", result["entity_key"])
        invoice.setdefault("vendor_event_id", invoice.get("vendor_event_id") or vendor_id)
        invoice.setdefault("occurred_at", occurred_fallback)
        invoice.setdefault("doc_ref", invoice.get("doc_ref") or payload.get("doc_ref"))
        invoice.setdefault("carrier", invoice.get("carrier") or payload.get("carrier"))
        invoice.setdefault(
            "raw_summary",
            invoice.get("raw_summary")
            or (transaction.get("kind") if transaction else None)
            or "invoice event",
        )
        if transaction.get("amount") and not invoice.get("amount"):
            invoice["amount"] = str(transaction["amount"])
        result["invoice"] = invoice
        result["shipment"] = None
        result["unclassified"] = None

    else:
        unclassified = dict(result.get("unclassified") or {})
        unclassified.setdefault("classification", "UNCLASSIFIED")
        unclassified.setdefault("entity_key", result["entity_key"])
        unclassified.setdefault("vendor_event_id", unclassified.get("vendor_event_id") or vendor_id)
        unclassified.setdefault("occurred_at", occurred_fallback)
        unclassified.setdefault(
            "summary",
            unclassified.get("summary") or payload.get("subject") or payload.get("body", "")[:200] or "unclassified",
        )
        result["unclassified"] = unclassified
        result["shipment"] = None
        result["invoice"] = None

    return result
