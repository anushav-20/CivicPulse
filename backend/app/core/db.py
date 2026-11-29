"""Database engine and per-request sessions that carry the Row-Level Security context.

Each transaction sets `app.user_id` and `app.role`; the policies in db/schema.sql use them to
decide which rows (saved comparisons, tracked bills, advanced datasets, admin tables) are visible.
Anonymous visitors run with an empty user and the role 'public'.
"""
from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _apply(session: Session, connection) -> None:
    ctx = session.info.get("rls", {})
    connection.execute(
        text("SELECT set_config('app.user_id', :uid, true), set_config('app.role', :role, true)"),
        {"uid": str(ctx.get("user_id") or ""), "role": ctx.get("role") or "public"},
    )


@event.listens_for(Session, "after_begin")
def _set_rls_context(session, transaction, connection):
    _apply(session, connection)


def set_context(session: Session, *, user_id: int | None, role: str | None) -> None:
    session.info["rls"] = {"user_id": user_id, "role": role}
    if session.in_transaction():
        _apply(session, session.connection())


def get_db() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
