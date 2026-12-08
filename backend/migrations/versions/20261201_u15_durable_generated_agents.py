"""Persist workflow-scoped generated agent definitions.

Revision ID: u15_durable_generated_agents
Revises: u14_password_auth
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "u15_durable_generated_agents"
down_revision: str | None = "u14_password_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable is intentional: fixed-registry agents do not need a snapshot and every
    # workflow created before this migration remains valid without a table rewrite.
    op.add_column(
        "workflow_nodes",
        sa.Column(
            "agent_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("workflow_nodes", "agent_snapshot")
