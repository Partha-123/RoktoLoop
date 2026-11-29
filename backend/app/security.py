"""Passwords, tokens, current user, role checks, rate limiting."""
from __future__ import annotations

import calendar
import hmac

import hashlib
import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from .config import SECRET, settings
from .db import get_db
from .models import User, utcnow

COOKIE = "rl_session"
_ph = PasswordHasher()


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except VerificationError:
        return False
    except Exception:
        return False


def make_token(user_id: str) -> str:
    now = utcnow()
    return jwt.encode({"sub": user_id, "iat": now, "exp": now + timedelta(minutes=settings.token_minutes)},
                      SECRET, algorithm="HS256")


def set_session(resp: Response, user_id: str) -> None:
    resp.set_cookie(COOKIE, make_token(user_id), httponly=True, samesite="lax", secure=settings.is_prod,
                    max_age=settings.token_minutes * 60, path="/")


def clear_session(resp: Response) -> None:
    resp.delete_cookie(COOKIE, path="/")


def api_error(status: int, code: str, **data) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, **data})


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    tok = request.cookies.get(COOKIE)
    if not tok:
        auth = request.headers.get("authorization", "")
        tok = auth[7:] if auth.lower().startswith("bearer ") else None
    if not tok:
        return None
    try:
        claims = jwt.decode(tok, SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    user = db.get(User, claims.get("sub"))
    if not user or not user.is_active:
        return None
    if user.sessions_valid_after and claims.get("iat", 0) < calendar.timegm(user.sessions_valid_after.timetuple()):
        return None  # issued before a password reset or "log out everywhere"
    return user


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise api_error(401, "AUTH_REQUIRED")
    return user


def require_roles(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise api_error(403, "FORBIDDEN")
        return user
    dep.roles = set(roles)  # read by scripts/gen_api_doc.py
    return dep


def require_csrf(request: Request) -> None:
    """Cookie auth + SameSite=Lax blocks cross-site POSTs from forms; we also
    require a custom header that cross-site pages cannot set without CORS."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.headers.get("x-requested-with") != "roktoloop":
        raise api_error(403, "CSRF_HEADER_MISSING")


# ---------------------------------------------------------------- rate limiting
class RateLimiter:
    """In-process sliding window. Fine for one instance; use Redis if scaled out."""

    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: int) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                raise api_error(429, "RATE_LIMITED", retry_after=int(window_s - (now - q[0])) + 1)
            q.append(now)

    def reset(self):
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    """The visitor's IP. Behind our own proxy (Cloudflare Pages Function) every request
    arrives from the proxy, so the proxy forwards the real IP in X-RL-Client-IP together
    with a shared secret. The header is trusted only when that secret matches, so a
    visitor calling the API directly cannot spoof another IP."""
    if settings.serverless:  # Vercel's edge overwrites this header; visitors cannot set it
        return request.headers.get("x-real-ip", "?")[:64]
    secret = settings.proxy_secret
    if secret and hmac.compare_digest(request.headers.get("x-rl-proxy-secret", ""), secret):
        fwd = request.headers.get("x-rl-client-ip", "").strip()
        if fwd:
            return fwd[:64]
    return request.client.host if request.client else "?"


def shared_rate_check(key: str, limit: int, window_s: int) -> None:
    """Fixed window counted in the database, so the limit holds across all
    serverless instances. Keys are hashed: no IP address is stored."""
    from sqlalchemy import text
    from .db import SessionLocal
    now = int(time.time())
    hashed = hashlib.sha256((settings.phone_hash_salt + key).encode()).hexdigest()
    with SessionLocal() as db:
        n = db.execute(text(
            "INSERT INTO rate_hits (key, window_start, hits) VALUES (:k, :w, 1) "
            "ON CONFLICT (key, window_start) DO UPDATE SET hits = rate_hits.hits + 1 RETURNING hits"),
            {"k": hashed, "w": now - now % window_s}).scalar_one()
        db.commit()
    if n > limit:
        raise api_error(429, "RATE_LIMITED", retry_after=window_s - now % window_s)


def rate_limit(name: str, limit: int, window_s: int):
    def dep(request: Request):
        key = f"{name}:{client_ip(request)}"
        if settings.serverless:
            shared_rate_check(key, limit, window_s)
        else:
            limiter.check(key, limit, window_s)
    return dep


# ---------------------------------------------------------------- phones
BD_PHONE = re.compile(r"^(?:\+?88)?(01[3-9]\d{8})$")


def normalize_phone(raw: str) -> str | None:
    digits = re.sub(r"[\s\-()]", "", raw.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")))
    m = BD_PHONE.match(digits)
    return m.group(1) if m else None


def phone_hash(phone: str) -> str:
    return hashlib.sha256((settings.phone_hash_salt + phone).encode()).hexdigest()


def mask_phone(phone: str) -> str:
    return "•" * max(0, len(phone) - 3) + phone[-3:]


MASK_IN_TEXT = re.compile(r"(?:\+?88)?0?1[3-9][\d\s-]{8,10}")


def mask_phones_in_text(text: str) -> str:
    t = text.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    return MASK_IN_TEXT.sub("[phone]", t)
