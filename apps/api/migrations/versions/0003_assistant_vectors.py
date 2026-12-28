"""Keep derived vectors in PostgreSQL. SQLite uses an in-memory search index."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    # The extension is shared across schemas. Use a qualified type and operator
    # even when the application's search_path includes only an isolated schema.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    op.execute("""
        CREATE TABLE assistant_vectors (
            scope text NOT NULL CHECK (scope IN ('local', 'sandbox', 'example')),
            passage_id text NOT NULL,
            fingerprint varchar(64) NOT NULL,
            embedding public.vector(1024) NOT NULL,
            PRIMARY KEY (scope, passage_id)
        )
    """)


def downgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        # Other schemas can depend on the extension.
        op.drop_table("assistant_vectors")
