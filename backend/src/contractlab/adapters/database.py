"""Short synchronous PostgreSQL transactions; no SQLite fallback."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.orm import Session

from contractlab.settings import settings


def database_url(database: str | None = None) -> URL:
    cfg = settings()
    return URL.create(
        "postgresql+psycopg",
        username=cfg.db_user,
        password=cfg.secret("db-password"),
        host="127.0.0.1",
        port=cfg.ports["db"],
        database=database or cfg.db_name,
    )


@lru_cache
def engine() -> Engine:
    return create_engine(
        database_url(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=2,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )


@contextmanager
def transaction() -> Iterator[Session]:
    with Session(engine(), expire_on_commit=False) as session, session.begin():
        yield session


def ready() -> bool:
    try:
        with engine().connect() as connection:
            return (
                connection.execute(text("select version_num from alembic_version")).scalar()
                == "0001"
            )
    except Exception:
        return False


def create_database() -> None:
    cfg = settings()
    admin = create_engine(
        database_url("postgres"), isolation_level="AUTOCOMMIT", hide_parameters=True
    )
    try:
        with admin.connect() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": cfg.db_name}
            ).scalar()
            if not exists:
                # Identifier comes only from local init UUID; quote through the dialect.
                quoted = connection.dialect.identifier_preparer.quote(cfg.db_name)
                connection.execute(text("CREATE DATABASE " + quoted))
    finally:
        admin.dispose()


if __name__ == "__main__" and sys.argv[1:] == ["create"]:
    create_database()
    print("Installation database ready")
