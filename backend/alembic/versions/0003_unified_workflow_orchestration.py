"""Add unified workflow orchestration, transactional budget reservations, and patch approvals.

Revision ID: 0003_unified_orchestration
Revises: 0002_outcome_projects
Create Date: 2026-12-04
"""

from __future__ import annotations

from alembic import op

from orbit.db.models import (
    Base,
    BudgetReservationRecord,
    PatchApprovalRecord,
    UnifiedWorkflowRunRecord,
)

revision = "0003_unified_orchestration"
down_revision = "0002_outcome_projects"
branch_labels = None
depends_on = None

_NEW_TABLES = [
    UnifiedWorkflowRunRecord.__table__,
    BudgetReservationRecord.__table__,
    PatchApprovalRecord.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=_NEW_TABLES, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=list(reversed(_NEW_TABLES)), checkfirst=True)
