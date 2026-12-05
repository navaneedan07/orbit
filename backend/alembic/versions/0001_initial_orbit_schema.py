"""Initial ORBIT relational schema (19 tables).

Revision ID: 0001_initial_orbit
Revises:
Create Date: 2026-12-03
"""

from __future__ import annotations

from alembic import op

from orbit.db.models import Base

revision = "0001_initial_orbit"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
