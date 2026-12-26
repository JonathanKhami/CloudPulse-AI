"""Keep private alert state separate from measured host samples."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    table = op.create_table(
        "incident_state",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("snapshot", sa.Text(), nullable=True),
        sa.CheckConstraint("id = 1", name="single_incident_state"),
    )
    # A stable row supports transactional locking even on the first write.
    op.bulk_insert(table, [{"id": 1, "snapshot": None}])


def downgrade() -> None:
    op.drop_table("incident_state")
