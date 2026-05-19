import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class WebhookStatusEnum(str, enum.Enum):
    received = "received"
    processing = "processing"
    processed = "processed"
    duplicate = "duplicate"
    failed = "failed"


class EntityTypeEnum(str, enum.Enum):
    shipment = "shipment"
    invoice = "invoice"
    unclassified = "unclassified"


class RawWebhook(Base):
    __tablename__ = "raw_webhooks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    headers: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[WebhookStatusEnum] = mapped_column(
        Enum(WebhookStatusEnum, name="webhook_status"),
        nullable=False,
        default=WebhookStatusEnum.received,
    )
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    idempotency_key_header: Mapped[str | None] = mapped_column(String(512), nullable=True)
    vendor_id_header: Mapped[str | None] = mapped_column(String(256), nullable=True)
    retry_count: Mapped[int] = mapped_column(default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    entity_events: Mapped[list["EntityEvent"]] = relationship(back_populates="raw_webhook")


class Entity(Base):
    __tablename__ = "entities"

    entity_key: Mapped[str] = mapped_column(String(512), primary_key=True)
    entity_type: Mapped[EntityTypeEnum] = mapped_column(Enum(EntityTypeEnum, name="entity_type"), nullable=False)
    current_state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    events: Mapped[list["EntityEvent"]] = relationship(back_populates="entity", order_by="EntityEvent.occurred_at")


class EntityEvent(Base):
    __tablename__ = "entity_events"
    __table_args__ = (
        UniqueConstraint("entity_key", "idempotency_key", name="uq_entity_idempotency"),
        Index("ix_entity_events_entity_occurred", "entity_key", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entity_key: Mapped[str] = mapped_column(String(512), ForeignKey("entities.entity_key"), nullable=False)
    raw_webhook_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raw_webhooks.id"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(512), nullable=False)
    canonical_state: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    normalized: Mapped[dict] = mapped_column(JSONB, nullable=False)
    applied: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    entity: Mapped["Entity"] = relationship(back_populates="events")
    raw_webhook: Mapped["RawWebhook"] = relationship(back_populates="entity_events")
