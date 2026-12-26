"""Run migrations against the same store the collector uses."""

import sqlalchemy as sa
from alembic import context

from app.storage import database_url, metadata

# Tests pass a temporary database through Alembic's Python API.
url = context.config.attributes.get("url") or database_url()

if context.is_offline_mode():
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
