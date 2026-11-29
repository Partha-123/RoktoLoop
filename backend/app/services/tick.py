"""One pass of the background worker, callable from cron (serverless hosting)."""
from __future__ import annotations

import logging
import time

from sqlalchemy import text

from ..config import settings
from ..db import SessionLocal
from ..models import utcnow

log = logging.getLogger("roktoloop.tick")
LOCK = 7216001


def run_tick() -> dict:
    """QDPA waves, expiry, plan cycles, reminders, notification delivery. A database
    lock makes overlapping calls harmless: the second returns at once."""
    from .alerting import run_due
    from .notify import dispatch_pending
    from .recurring import run_scheduler, wake_paused
    with SessionLocal() as guard:
        postgres = guard.get_bind().dialect.name == "postgresql"
        if postgres and not guard.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK}).scalar():
            return {"busy": True}
        if not postgres:
            guard.rollback()  # SQLite (local): do not hold the single write lock
        due = run_due(SessionLocal, utcnow())
        plans = run_scheduler(SessionLocal, utcnow())
        with SessionLocal() as db:
            wake_paused(db, utcnow())
            db.execute(text("DELETE FROM rate_hits WHERE window_start < :t"), {"t": int(time.time()) - 172800})
            sent = dispatch_pending(db)
            db.commit()
        guard.rollback()
    return {"requests": len(due), "cycles": len(plans["cycles"]), "errors": plans["errors"], "notifications": sent}


def after_create() -> None:
    """Serverless: send the first wave now instead of waiting for the next cron call."""
    if settings.serverless:
        try:
            run_tick()
        except Exception:
            log.exception("tick after create failed")  # the next cron call catches up
