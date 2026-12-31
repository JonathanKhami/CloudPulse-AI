"""Run migrations against the same store the collector uses."""

import sqlalchemy as sa
from alembic import context

from app import devices  # noqa: F401 - register fleet tables
from app.routes import releases  # noqa: F401 - register release history
from app.storage import database_url, metadata


def include_postgres_name(name: str | None, type_: str, _parents: object) -> bool:
    # Revision 0003 manages this pgvector table with explicit SQL outside SQLAlchemy
    # metadata. Reflecting it would propose dropping the table on autogenerate.
    return not (type_ == "table" and name == "assistant_vectors")


# Tests pass a temporary database through Alembic's Python API.
url = context.config.attributes.get("url") or database_url()

if context.is_offline_mode():
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=metadata,
            include_name=include_postgres_name if connection.dialect.name == "postgresql" else None,
        )
        with context.begin_transaction():
            context.run_migrations()
