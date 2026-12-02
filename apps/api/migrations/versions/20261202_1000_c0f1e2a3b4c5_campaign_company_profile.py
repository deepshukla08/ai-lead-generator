"""link campaigns to the company that is selling

Revision ID: c0f1e2a3b4c5
Revises: 7514d9ecfcd5
Create Date: 2026-12-02 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c0f1e2a3b4c5"
down_revision: str | None = "7514d9ecfcd5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "campaigns",
        sa.Column("company_profile_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_campaigns_company_profile_id_company_profiles"),
        "campaigns",
        "company_profiles",
        ["company_profile_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        op.f("ix_campaigns_company_profile_id"), "campaigns", ["company_profile_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_campaigns_company_profile_id"), table_name="campaigns")
    op.drop_constraint(
        op.f("fk_campaigns_company_profile_id_company_profiles"), "campaigns", type_="foreignkey"
    )
    op.drop_column("campaigns", "company_profile_id")
