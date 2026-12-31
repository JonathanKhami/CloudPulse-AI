"""Keep agent readings separate from the host sampler and record service releases."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "devices",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(48), nullable=False),
        sa.Column("token_hash", sa.String(64), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("uq_devices_lower_name", "devices", [sa.text("lower(name)")], unique=True)
    op.create_table(
        "device_readings",
        sa.Column(
            "device_id",
            sa.String(32),
            sa.ForeignKey("devices.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("time", sa.DateTime(timezone=True), primary_key=True),
        *(sa.Column(k, sa.Double, nullable=False) for k in ("cpu", "memory", "disk")),
        *(
            sa.CheckConstraint(f"{k} BETWEEN 0 AND 100", name=f"valid_device_{k}")
            for k in ("cpu", "memory", "disk")
        ),
    )
    op.create_index("ix_device_readings_time", "device_readings", ["time"])
    op.create_table(
        "releases",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("service", sa.String(48), nullable=False),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("revision", sa.String(40), nullable=False),
        sa.Column("time", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action IN ('deploy','rollback')", name="valid_release_action"),
    )


def downgrade() -> None:
    op.drop_table("releases")
    op.drop_table("device_readings")
    op.drop_table("devices")
