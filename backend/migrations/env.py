from alembic import context
from sqlalchemy import text

from contractlab.adapters.database import engine
from contractlab.adapters.models import Base

target_metadata = Base.metadata

if context.is_offline_mode():
    raise RuntimeError("Migrations require the installation database and singleton lock")
else:
    with engine().connect() as connection:
        connection.execute(text("select pg_advisory_lock(452003)"))
        connection.commit()
        try:
            context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
            with context.begin_transaction():
                context.run_migrations()
        finally:
            connection.execute(text("select pg_advisory_unlock(452003)"))
            connection.commit()
