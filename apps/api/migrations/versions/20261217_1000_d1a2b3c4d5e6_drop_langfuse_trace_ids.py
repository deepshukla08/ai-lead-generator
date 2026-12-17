"""drop the langfuse trace id columns (Langfuse was never wired in)

Revision ID: d1a2b3c4d5e6
Revises: c0f1e2a3b4c5
Create Date: 2026-12-17 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1a2b3c4d5e6"
down_revision: str | None = "c0f1e2a3b4c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("agent_executions", "research")


def upgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "langfuse_trace_id")


def downgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("langfuse_trace_id", sa.String(length=128), nullable=True))
