"""Database engine and sessions.

SQLite (local dev, zero install) and PostgreSQL (production) share one code
path. Request-level locking uses SELECT ... FOR UPDATE; on SQLite every write
transaction starts with BEGIN IMMEDIATE, which gives the same guarantee
(one writer at a time), so the over-commit protection holds on both.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    if url.startswith("sqlite"):
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(eng, "connect")
        def _sqlite_connect(dbapi_conn, _):
            dbapi_conn.isolation_level = None          # let us emit BEGIN ourselves
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
            dbapi_conn.execute("PRAGMA journal_mode=WAL")
            dbapi_conn.execute("PRAGMA busy_timeout=30000")

        @event.listens_for(eng, "begin")
        def _sqlite_begin(conn):
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        return eng
    if settings.serverless:
        # Many short-lived instances behind a transaction pooler: let the pooler pool,
        # and never use server-side prepared statements.
        from sqlalchemy.pool import NullPool
        return create_engine(url, poolclass=NullPool, connect_args={"prepare_threshold": None})
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope(factory=None) -> Iterator[Session]:
    db = (factory or SessionLocal)()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def init_db(eng=None) -> None:
    from . import models  # noqa: F401  (register tables)
    Base.metadata.create_all(eng or engine)
    from .services.eligibility import seed_reference_data
    db = Session(bind=eng or engine)
    try:
        seed_reference_data(db)  # idempotent defaults (types, cooldowns, badges)
        db.commit()
    finally:
        db.close()
