"""Store timestamped local infrastructure metrics"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "metric_samples",
        sa.Column("host", sa.String(length=128), nullable=False),
        sa.Column("time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("cpu_percent", sa.Double(), nullable=True),
        sa.Column("memory_percent", sa.Double(), nullable=True),
        sa.Column("memory_used_bytes", sa.BigInteger(), nullable=True),
        sa.Column("memory_total_bytes", sa.BigInteger(), nullable=True),
        sa.Column("disk_percent", sa.Double(), nullable=True),
        sa.Column("disk_used_bytes", sa.BigInteger(), nullable=True),
        sa.Column("disk_total_bytes", sa.BigInteger(), nullable=True),
        sa.Column("inbound_mbps", sa.Double(), nullable=True),
        sa.Column("outbound_mbps", sa.Double(), nullable=True),
        sa.Column("uptime_seconds", sa.BigInteger(), nullable=True),
        sa.Column("latency_ms", sa.Double(), nullable=True),
        sa.Column("error_rate_percent", sa.Double(), nullable=True),
        sa.Column("requests", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("source = 'local'", name="local_source"),
        sa.CheckConstraint("cpu_percent BETWEEN 0 AND 100", name="valid_cpu"),
        sa.CheckConstraint("disk_percent BETWEEN 0 AND 100", name="valid_disk"),
        sa.CheckConstraint(
            "disk_used_bytes >= 0 AND disk_total_bytes >= 0 "
            "AND disk_used_bytes <= disk_total_bytes",
            name="valid_disk_bytes",
        ),
        sa.CheckConstraint("error_rate_percent BETWEEN 0 AND 100", name="valid_error_rate"),
        sa.CheckConstraint("inbound_mbps >= 0 AND outbound_mbps >= 0", name="valid_traffic"),
        sa.CheckConstraint("length(host) BETWEEN 1 AND 128", name="valid_host_length"),
        sa.CheckConstraint("memory_percent BETWEEN 0 AND 100", name="valid_memory"),
        sa.CheckConstraint(
            "memory_used_bytes >= 0 AND memory_total_bytes >= 0 "
            "AND memory_used_bytes <= memory_total_bytes",
            name="valid_memory_bytes",
        ),
        sa.CheckConstraint("requests >= 0 AND latency_ms >= 0", name="valid_api"),
        sa.CheckConstraint("uptime_seconds >= 0", name="valid_uptime"),
        sa.PrimaryKeyConstraint("host", "time"),
    )
    op.create_index("ix_metric_samples_time", "metric_samples", ["time"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_metric_samples_time", table_name="metric_samples")
    op.drop_table("metric_samples")
