"""initial schema

Revision ID: 001
Revises:
Create Date: 2026-05-18

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

webhook_status = postgresql.ENUM(
    "received",
    "processing",
    "processed",
    "duplicate",
    "failed",
    name="webhook_status",
    create_type=True,
)

entity_type = postgresql.ENUM(
    "shipment",
    "invoice",
    "unclassified",
    name="entity_type",
    create_type=True,
)


def upgrade() -> None:
    op.create_table(
        "raw_webhooks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("headers", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("status", webhook_status, nullable=False, server_default="received"),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("idempotency_key_header", sa.String(512), nullable=True),
        sa.Column("vendor_id_header", sa.String(256), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_raw_webhooks_payload_hash", "raw_webhooks", ["payload_hash"])

    op.create_table(
        "entities",
        sa.Column("entity_key", sa.String(512), primary_key=True),
        sa.Column("entity_type", entity_type, nullable=False),
        sa.Column("current_state", sa.String(64), nullable=True),
        sa.Column("last_occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "entity_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("entity_key", sa.String(512), sa.ForeignKey("entities.entity_key"), nullable=False),
        sa.Column("raw_webhook_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("raw_webhooks.id"), nullable=False),
        sa.Column("idempotency_key", sa.String(512), nullable=False),
        sa.Column("canonical_state", sa.String(64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("normalized", postgresql.JSONB(), nullable=False),
        sa.Column("applied", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("entity_key", "idempotency_key", name="uq_entity_idempotency"),
    )
    op.create_index("ix_entity_events_entity_occurred", "entity_events", ["entity_key", "occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_entity_events_entity_occurred", table_name="entity_events")
    op.drop_table("entity_events")
    op.drop_table("entities")
    op.drop_index("ix_raw_webhooks_payload_hash", table_name="raw_webhooks")
    op.drop_table("raw_webhooks")
    entity_type.drop(op.get_bind(), checkfirst=True)
    webhook_status.drop(op.get_bind(), checkfirst=True)
