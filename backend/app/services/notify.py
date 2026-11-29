"""Notifications: written in the same transaction as the change (outbox),
delivered later by the worker.

Channels
* in-app — always (the row itself; shown in the bell/inbox)
* email  — only if SMTP_* is configured; otherwise logged as "skipped"
* push   — only if VAPID keys are configured, pywebpush is installed and the
           user has a subscription; otherwise "skipped"
Nothing is claimed as sent unless the provider accepted it.
"""
from __future__ import annotations

import json
import logging
import smtplib
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.messages import render_notification, render_title

from ..config import settings
from ..models import Notification, PushSubscription, User, utcnow

log = logging.getLogger("roktoloop.notify")
URGENT_EMAIL_KINDS = {"ALERT_NEW", "PASSWORD_RESET", "CONTRIBUTION_SUBMITTED", "REQUEST_FULFILLED",
                      "CONTRIBUTION_CONFIRMED", "REQUEST_ESCALATED"}
PUSH_KINDS = {"ALERT_NEW", "CONTRIBUTION_SUBMITTED", "CONTRIBUTION_CONFIRMED", "REQUEST_FULFILLED",
              "REQUEST_NEEDS_DONORS", "CONTRIBUTION_CANCELLED", "BADGE_EARNED", "COOLDOWN_ENDED",
              "PLAN_CYCLE_CREATED", "REQUEST_RARE_WIDENING"}


def notify(db: Session, user_id: str, kind: str, request_id: str | None = None, **payload) -> None:
    """Queue one notification. Identical kind+request+payload for the same user
    within 10 minutes is dropped (no spam)."""
    since = utcnow() - timedelta(minutes=10)
    key = json.dumps(payload, sort_keys=True, default=str)
    recent = db.scalars(select(Notification.payload).where(
        Notification.user_id == user_id, Notification.kind == kind, Notification.request_id == request_id,
        Notification.created_at >= since)).all()
    if any(json.dumps(p, sort_keys=True, default=str) == key for p in recent):
        return
    for pending in db.new:  # same message already queued in this transaction
        if (isinstance(pending, Notification) and pending.user_id == user_id and pending.kind == kind
                and pending.request_id == request_id
                and json.dumps(pending.payload, sort_keys=True, default=str) == key):
            return
    db.add(Notification(user_id=user_id, kind=kind, request_id=request_id, payload=payload))


def alert_blocked(db: Session, donor_id: str, request_id: str) -> str | None:
    """Re-check an alert right before it is delivered (also covers retries)."""
    from ..models import BloodRequest, DonorAlert, DonorProfile
    from .eligibility import check_donor
    req = db.get(BloodRequest, request_id)
    prof = db.get(DonorProfile, donor_id)
    alert = db.scalar(select(DonorAlert).where(DonorAlert.request_id == request_id, DonorAlert.donor_id == donor_id))
    if req is None or prof is None:
        return "GONE"
    if alert is not None and alert.state == "withdrawn":
        return "WITHDRAWN"
    if req.status in ("cancelled", "expired", "completed") or req.fulfillment_status == "fulfilled":
        return "REQUEST_CLOSED"
    ok, why, _ = check_donor(db, prof, req.product_type)
    if not ok:
        if alert is not None and alert.state in ("sent", "delivered", "viewed", "interested"):
            alert.state = "withdrawn"
        return why
    return None


def text_for(n: Notification, lang: str) -> tuple[str, str]:
    return render_title(n.kind, lang), render_notification(n.kind, lang, **(n.payload or {}))


def _send_email(to: str, subject: str, body: str) -> str:
    if not settings.smtp_host:
        if settings.is_prod:  # never log addresses or reset links in production
            log.info("email skipped: SMTP not configured")
        else:
            log.info("[email skipped: SMTP not configured] to=%s subject=%s body=%s", to, subject, body)
        return "skipped"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
        s.starttls()
        if settings.smtp_user:
            s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)
    return "sent"


def _send_push(db: Session, user_id: str, title: str, body: str, url: str) -> str:
    if not (settings.vapid_public and settings.vapid_private):
        return "skipped"
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        return "skipped"
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id)).all()
    if not subs:
        return "no_subscription"
    ok = False
    for s in subs:
        try:
            webpush({"endpoint": s.endpoint, "keys": {"p256dh": s.p256dh, "auth": s.auth}},
                    json.dumps({"title": title, "body": body, "url": url}),
                    vapid_private_key=settings.vapid_private, vapid_claims={"sub": settings.vapid_subject}, ttl=3600)
            ok = True
        except WebPushException as e:  # expired subscription -> remove it
            if e.response is not None and e.response.status_code in (404, 410):
                db.delete(s)
            log.warning("push failed: %s", e)
    return "sent" if ok else "failed"


def dispatch_pending(db: Session, limit: int = 100) -> int:
    """Worker step: deliver queued notifications through optional channels."""
    rows = db.scalars(select(Notification).where(Notification.dispatched_at.is_(None), Notification.attempts < 5)
                      .order_by(Notification.created_at).limit(limit)).all()
    for n in rows:
        user = db.get(User, n.user_id)
        if user is None:
            n.dispatched_at = utcnow()
            continue
        if n.kind == "ALERT_NEW" and n.request_id:
            why = alert_blocked(db, n.user_id, n.request_id)
            if why:  # defence in depth: cooldown / opt-out / withdrawn since the alert was queued
                n.channels, n.dispatched_at = {**(n.channels or {}), "suppressed": why}, utcnow()
                n.read_at = n.read_at or n.dispatched_at
                continue
        title, body = text_for(n, user.preferred_language)
        url = f"/requests/{n.request_id}" if n.request_id else "/notifications"
        if n.kind == "PASSWORD_RESET":
            url = n.payload.get("link", url)
        ch = dict(n.channels or {})
        n.attempts += 1
        try:
            if n.kind in PUSH_KINDS and ch.get("push") not in ("sent",):
                ch["push"] = _send_push(db, user.id, title, body, url)
            if n.kind in URGENT_EMAIL_KINDS and ch.get("email") not in ("sent", "skipped"):
                ch["email"] = _send_email(user.email, f"RoktoLoop — {title}", body)
            n.dispatched_at = utcnow()
        except Exception as e:  # keep for retry
            log.warning("dispatch failed (attempt %s): %s", n.attempts, e)
            ch["error"] = type(e).__name__
        n.channels = ch
    return len(rows)


def serialize(n: Notification, lang: str) -> dict:
    title, body = text_for(n, lang)
    return {"id": n.id, "kind": n.kind, "request_id": n.request_id, "title": title, "body": body,
            "created_at": n.created_at.isoformat() + "Z", "read": n.read_at is not None, "channels": n.channels}

