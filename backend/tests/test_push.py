"""Web Push end to end against a local stand-in push service.

A real browser hands the app an endpoint on Google/Mozilla/Apple's push
service. Here we play both roles: we create the browser's key pair, run a tiny
HTTP server as the push service, let the backend send, then decrypt the body
exactly as the browser would. This proves the VAPID signature and the payload
encryption are correct without any external service.
"""
from __future__ import annotations

import base64
import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

pywebpush = pytest.importorskip("pywebpush")
http_ece = pytest.importorskip("http_ece")
import jwt  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.models import PushSubscription, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services import notify as notify_mod  # noqa: E402


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class _PushService(BaseHTTPRequestHandler):
    received: list[dict] = []
    status = 201

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _PushService.received.append({"headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        self.send_response(_PushService.status)
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture()
def push_service():
    _PushService.received, _PushService.status = [], 201
    srv = HTTPServer(("127.0.0.1", 0), _PushService)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}/push/abc"
    srv.shutdown()


@pytest.fixture()
def vapid(monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    priv = b64(key.private_numbers().private_value.to_bytes(32, "big"))
    pub = b64(key.public_key().public_bytes(serialization.Encoding.X962,
                                            serialization.PublicFormat.UncompressedPoint))
    # Settings is frozen: swap in a copy with test keys for the notify module.
    monkeypatch.setattr(notify_mod, "settings", dataclasses.replace(
        settings, vapid_private=priv, vapid_public=pub, vapid_subject="mailto:admin@roktoloop.local"))
    return key


def _user_with_subscription(endpoint: str):
    Base.metadata.drop_all(engine)
    init_db()
    browser_key = ec.generate_private_key(ec.SECP256R1())
    auth = b"0123456789abcdef"
    with SessionLocal() as db:
        u = User(email="push@test.bd", phone="01711111199", full_name="Push User",
                 password_hash=hash_password("x-pass-1234"))
        db.add(u)
        db.flush()
        db.add(PushSubscription(user_id=u.id, endpoint=endpoint, auth=b64(auth),
                                p256dh=b64(browser_key.public_key().public_bytes(
                                    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))))
        db.commit()
        return u.id, browser_key, auth


def test_push_is_signed_and_decryptable(push_service, vapid):
    uid, browser_key, auth = _user_with_subscription(push_service)
    with SessionLocal() as db:
        out = notify_mod._send_push(db, uid, "রক্ত প্রয়োজন", "A+ · Enam Medical", "/requests/1")
    assert out == "sent"
    (msg,) = _PushService.received
    # VAPID: a JWT signed by our key, audience = the push service origin.
    authz = msg["headers"]["authorization"]
    assert authz.startswith("vapid t=")
    token = authz.split("t=")[1].split(",")[0]
    pem = vapid.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    claims = jwt.decode(token, pem, algorithms=["ES256"], audience=push_service.rsplit("/push", 1)[0])
    assert claims["sub"] == "mailto:admin@roktoloop.local"
    # Payload: aes128gcm-encrypted to the browser's key; decrypt like the browser does.
    assert msg["headers"]["content-encoding"] == "aes128gcm"
    plain = http_ece.decrypt(msg["body"], private_key=browser_key, auth_secret=auth, version="aes128gcm")
    assert json.loads(plain) == {"title": "রক্ত প্রয়োজন", "body": "A+ · Enam Medical", "url": "/requests/1"}


def test_expired_subscription_is_removed(push_service, vapid):
    uid, _, _ = _user_with_subscription(push_service)
    _PushService.status = 410  # push service: subscription gone
    with SessionLocal() as db:
        assert notify_mod._send_push(db, uid, "t", "b", "/") == "failed"
        db.commit()
        assert db.query(PushSubscription).count() == 0


def test_push_skipped_without_keys(monkeypatch, push_service):
    uid, _, _ = _user_with_subscription(push_service)
    monkeypatch.setattr(notify_mod, "settings", dataclasses.replace(settings, vapid_private="", vapid_public=""))
    with SessionLocal() as db:
        assert notify_mod._send_push(db, uid, "t", "b", "/") == "skipped"
    assert _PushService.received == []
