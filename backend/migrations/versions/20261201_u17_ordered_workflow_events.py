"""Give durable workflow events a monotonic replay order.

Revision ID: u17_ordered_workflow_events
Revises: u16_effective_budget
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "u17_ordered_workflow_events"
down_revision: str | None = "u16_effective_budget"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Identity fills existing rows and assigns every future insert a database-ordered
    # cursor. This is deliberately independent of timestamps: PostgreSQL's ``now()``
    # is constant for an entire transaction.
    op.add_column(
        "network_events",
        sa.Column(
            "sequence",
            sa.BigInteger(),
            sa.Identity(always=False),
            nullable=False,
        ),
    )
    # Identity backfills existing rows in storage order. Re-number the legacy history
    # by its best available deterministic order before enforcing uniqueness; exact
    # within-transaction order did not exist before this migration.
    op.execute(
        sa.text(
            "WITH ordered AS ("
            "SELECT id, row_number() OVER (ORDER BY created_at, id) AS position "
            "FROM network_events"
            ") "
            "UPDATE network_events AS event "
            "SET sequence = ordered.position "
            "FROM ordered WHERE event.id = ordered.id"
        )
    )
    op.execute(
        sa.text(
            "SELECT setval("
            "pg_get_serial_sequence('network_events', 'sequence'), "
            "COALESCE((SELECT max(sequence) FROM network_events), 0) + 1, false"
            ")"
        )
    )
    op.create_unique_constraint(
        "uq_network_events_sequence",
        "network_events",
        ["sequence"],
    )
    op.create_index(
        "ix_network_events_workflow_sequence",
        "network_events",
        ["workflow_id", "sequence"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_network_events_workflow_sequence", table_name="network_events")
    op.drop_constraint(
        "uq_network_events_sequence",
        "network_events",
        type_="unique",
    )
    op.drop_column("network_events", "sequence")
