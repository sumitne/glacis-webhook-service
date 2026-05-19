import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domain.schemas import EntityType, LlmNormalizationResult, WebhookStatus
from app.domain.state_machine import should_apply_state_change
from app.persistence.models import Entity, EntityEvent, EntityTypeEnum, RawWebhook, WebhookStatusEnum


class WebhookRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_raw_webhook(
        self,
        payload: dict[str, Any],
        headers: dict[str, str],
        payload_hash_value: str,
        vendor_id: str | None,
        idempotency_key: str | None,
    ) -> tuple[RawWebhook, bool]:
        """Returns (webhook, is_fast_duplicate)."""
        existing = await self.session.execute(
            select(RawWebhook).where(
                RawWebhook.payload_hash == payload_hash_value,
                RawWebhook.status.in_([WebhookStatusEnum.processed, WebhookStatusEnum.duplicate]),
            ).limit(1)
        )
        prior = existing.scalar_one_or_none()
        if prior:
            webhook = RawWebhook(
                payload=payload,
                headers=headers,
                payload_hash=payload_hash_value,
                vendor_id_header=vendor_id,
                idempotency_key_header=idempotency_key,
                status=WebhookStatusEnum.duplicate,
                processed_at=datetime.now(UTC),
            )
            self.session.add(webhook)
            await self.session.flush()
            return webhook, True

        webhook = RawWebhook(
            payload=payload,
            headers=headers,
            payload_hash=payload_hash_value,
            vendor_id_header=vendor_id,
            idempotency_key_header=idempotency_key,
            status=WebhookStatusEnum.received,
        )
        self.session.add(webhook)
        await self.session.flush()
        return webhook, False

    async def get_webhook(self, receipt_id: uuid.UUID) -> RawWebhook | None:
        result = await self.session.execute(select(RawWebhook).where(RawWebhook.id == receipt_id))
        return result.scalar_one_or_none()

    async def claim_pending_webhooks(self, limit: int = 10) -> list[RawWebhook]:
        stmt = (
            select(RawWebhook)
            .where(RawWebhook.status == WebhookStatusEnum.received)
            .order_by(RawWebhook.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        result = await self.session.execute(stmt)
        webhooks = list(result.scalars().all())
        for w in webhooks:
            w.status = WebhookStatusEnum.processing
        await self.session.flush()
        return webhooks

    async def mark_webhook(
        self,
        webhook: RawWebhook,
        status: WebhookStatus,
        error_message: str | None = None,
    ) -> None:
        webhook.status = WebhookStatusEnum(status)
        webhook.error_message = error_message
        if status in ("processed", "duplicate", "failed"):
            webhook.processed_at = datetime.now(UTC)
        await self.session.flush()

    async def increment_retry(self, webhook: RawWebhook) -> None:
        webhook.retry_count += 1
        webhook.status = WebhookStatusEnum.received
        await self.session.flush()

    async def event_exists(self, entity_key: str, idempotency_key: str) -> bool:
        result = await self.session.execute(
            select(EntityEvent.id).where(
                EntityEvent.entity_key == entity_key,
                EntityEvent.idempotency_key == idempotency_key,
            ).limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def apply_normalization(
        self,
        webhook: RawWebhook,
        result: LlmNormalizationResult,
    ) -> tuple[bool, str]:
        """Returns (is_duplicate_event, reason)."""
        if await self.event_exists(result.entity_key, result.idempotency_key):
            return True, "duplicate_idempotency_key"

        entity_type = _classification_to_entity_type(result.classification)
        normalized_payload, canonical_state, occurred_at = _extract_event_fields(result)

        entity = await self._get_or_create_entity(result.entity_key, entity_type)

        decision = should_apply_state_change(
            entity_type=entity_type,
            current_state=entity.current_state,
            current_last_occurred_at=entity.last_occurred_at,
            new_state=canonical_state,
            new_occurred_at=occurred_at,
        )

        event = EntityEvent(
            entity_key=result.entity_key,
            raw_webhook_id=webhook.id,
            idempotency_key=result.idempotency_key,
            canonical_state=canonical_state,
            occurred_at=occurred_at,
            normalized=normalized_payload,
            applied=decision.applied,
        )

        try:
            async with self.session.begin_nested():
                self.session.add(event)
                await self.session.flush()
        except IntegrityError:
            return True, "duplicate_idempotency_race"

        if decision.applied:
            entity.current_state = decision.new_state
            entity.last_occurred_at = decision.new_last_occurred_at
            entity.metadata_ = normalized_payload

        return False, decision.reason

    async def _get_or_create_entity(self, entity_key: str, entity_type: EntityType) -> Entity:
        result = await self.session.execute(select(Entity).where(Entity.entity_key == entity_key))
        entity = result.scalar_one_or_none()
        if entity:
            return entity
        entity = Entity(
            entity_key=entity_key,
            entity_type=EntityTypeEnum(entity_type),
            metadata_={},
        )
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def get_entity(self, entity_key: str) -> Entity | None:
        result = await self.session.execute(
            select(Entity)
            .where(Entity.entity_key == entity_key)
            .options(selectinload(Entity.events))
        )
        return result.scalar_one_or_none()


def _classification_to_entity_type(classification: str) -> EntityType:
    return {"SHIPMENT": "shipment", "INVOICE": "invoice", "UNCLASSIFIED": "unclassified"}[classification]


def _extract_event_fields(result: LlmNormalizationResult) -> tuple[dict[str, Any], str, datetime]:
    if result.shipment:
        s = result.shipment
        return (
            s.model_dump(mode="json"),
            s.canonical_state,
            s.occurred_at,
        )
    if result.invoice:
        i = result.invoice
        return (
            i.model_dump(mode="json"),
            i.canonical_state,
            i.occurred_at,
        )
    if result.unclassified:
        u = result.unclassified
        return (
            u.model_dump(mode="json"),
            "UNCLASSIFIED",
            u.occurred_at,
        )
    raise ValueError("No normalized event in LLM result")
