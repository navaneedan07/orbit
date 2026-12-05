"""Add Outcome Intelligence Engine & Budget Optimizer project tables (additive).

Revision ID: 0002_outcome_projects
Revises: 0001_initial_orbit
Create Date: 2026-12-04
"""

from __future__ import annotations

from alembic import op

from orbit.db.models import (
    Base,
    EngineeringTaskRecord,
    ExecutionPlanRecord,
    OptimizationScenarioRecord,
    ProjectAnalysisRecord,
    ProjectExecutionEventRecord,
    ProjectOutcomeReportRecord,
    ProjectRecord,
    ProjectRequirementRecord,
)

revision = "0002_outcome_projects"
down_revision = "0001_initial_orbit"
branch_labels = None
depends_on = None

_NEW_TABLES = [
    ProjectRecord.__table__,
    ProjectAnalysisRecord.__table__,
    ProjectRequirementRecord.__table__,
    EngineeringTaskRecord.__table__,
    OptimizationScenarioRecord.__table__,
    ExecutionPlanRecord.__table__,
    ProjectExecutionEventRecord.__table__,
    ProjectOutcomeReportRecord.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=_NEW_TABLES, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=list(reversed(_NEW_TABLES)), checkfirst=True)
