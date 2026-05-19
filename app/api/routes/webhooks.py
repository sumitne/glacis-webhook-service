import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.schemas import EntityEventView, EntityView, WebhookAcceptedResponse, WebhookStatusView
from app.persistence.database import get_session
from app.persistence.models import EntityTypeEnum
from app.persistence.repository import WebhookRepository
from app.utils import payload_hash

router = APIRouter()


@router.post("/webhooks", status_code=status.HTTP_202_ACCEPTED, response_model=WebhookAcceptedResponse)
async def ingest_webhook(
    request: Request,
    session: AsyncSession = Depends(get_session),
    x_vendor_id: str | None = Header(None, alias="X-Vendor-Id"),
    x_idempotency_key: str | None = Header(None, alias="X-Idempotency-Key"),
) -> WebhookAcceptedResponse:
    try:
        payload: dict[str, Any] = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")

    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower().startswith("x-") or k.lower() == "content-type"
    }

    repo = WebhookRepository(session)
    hash_value = payload_hash(payload)
    webhook, _is_fast_dup = await repo.create_raw_webhook(
        payload=payload,
        headers=headers,
        payload_hash_value=hash_value,
        vendor_id=x_vendor_id,
        idempotency_key=x_idempotency_key,
    )
    await session.commit()

    return WebhookAcceptedResponse(receipt_id=str(webhook.id))


@router.get("/webhooks/{receipt_id}", response_model=WebhookStatusView)
async def get_webhook_status(
    receipt_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> WebhookStatusView:
    repo = WebhookRepository(session)
    webhook = await repo.get_webhook(receipt_id)
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")
    return WebhookStatusView(
        receipt_id=str(webhook.id),
        status=webhook.status.value,
        payload_hash=webhook.payload_hash,
        error_message=webhook.error_message,
        created_at=webhook.created_at,
        processed_at=webhook.processed_at,
    )


@router.get("/shipments/{entity_key:path}", response_model=EntityView)
async def get_shipment(
    entity_key: str,
    session: AsyncSession = Depends(get_session),
) -> EntityView:
    return await _get_entity(entity_key, EntityTypeEnum.shipment, session)


@router.get("/invoices/{entity_key:path}", response_model=EntityView)
async def get_invoice(
    entity_key: str,
    session: AsyncSession = Depends(get_session),
) -> EntityView:
    return await _get_entity(entity_key, EntityTypeEnum.invoice, session)


async def _get_entity(entity_key: str, expected_type: EntityTypeEnum, session: AsyncSession) -> EntityView:
    repo = WebhookRepository(session)
    entity = await repo.get_entity(entity_key)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")
    if entity.entity_type != expected_type:
        raise HTTPException(status_code=404, detail="Entity not found")
    return EntityView(
        entity_key=entity.entity_key,
        entity_type=entity.entity_type.value,
        current_state=entity.current_state,
        last_occurred_at=entity.last_occurred_at,
        metadata=entity.metadata_,
        events=[
            EntityEventView(
                id=str(e.id),
                canonical_state=e.canonical_state,
                occurred_at=e.occurred_at,
                applied=e.applied,
                normalized=e.normalized,
                created_at=e.created_at,
            )
            for e in sorted(entity.events, key=lambda x: x.occurred_at)
        ],
    )
