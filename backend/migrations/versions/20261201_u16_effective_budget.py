"""Persist the resolved budget used by a workflow.

Revision ID: u16_effective_budget
Revises: u15_durable_generated_agents
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "u16_effective_budget"
down_revision: str | None = "u15_durable_generated_agents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable preserves pre-existing and registered-agent workflows. New generative
    # runs always populate the resolved cap before their shell is committed.
    op.add_column(
        "workflows",
        sa.Column("effective_budget_usd", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("workflows", "effective_budget_usd")
