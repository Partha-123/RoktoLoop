from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Response
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import AuditLog, DonorProfile, PasswordResetToken, User, utcnow
from ..security import (
    api_error, clear_session, current_user, hash_password, normalize_phone, rate_limit, require_csrf, set_session,
    verify_password,
)
from ..services.notify import notify

router = APIRouter(prefix="/api/auth", tags=["auth"], dependencies=[Depends(require_csrf)])


class NewHospitalIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    name_bn: str = Field(default="", max_length=200)
    district: str = Field(min_length=2, max_length=80)
    lat: float | None = Field(default=None, ge=20.5, le=26.7)
    lon: float | None = Field(default=None, ge=88.0, le=92.7)


class StaffSignupIn(BaseModel):
    """Signing up as hospital staff: the hospital (from the list, or typed in), the job and the ID card photo.
    Without an ID card no account is created."""
    hospital_id: str | None = Field(default=None, max_length=36)
    new_hospital: NewHospitalIn | None = None
    job_title: str = Field(min_length=2, max_length=80)
    note: str = Field(default="", max_length=300)
    id_card: str = Field(default="", max_length=1_000_000)


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str
    password: str = Field(min_length=8, max_length=128)
    preferred_language: str = Field(default="bn", pattern="^(bn|en)$")
    staff: StaffSignupIn | None = None


# Login/forgot only look an address up, so they take a plain trimmed string.
# (EmailStr would reject reserved domains such as the seeded *.test demo accounts.)
LookupEmail = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=254)]


class LoginIn(BaseModel):
    email: LookupEmail
    password: str = Field(max_length=128)


class MeIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = None
    preferred_language: str | None = Field(default=None, pattern="^(bn|en)$")


class ForgotIn(BaseModel):
    email: LookupEmail


class ResetIn(BaseModel):
    token: str = Field(min_length=20)
    password: str = Field(min_length=8, max_length=128)


def me_out(u: User, db: Session) -> dict:
    prof = db.get(DonorProfile, u.id)
    return {"id": u.id, "full_name": u.full_name, "email": u.email, "phone": u.phone, "role": u.role,
            "hospital_id": u.hospital_id, "preferred_language": u.preferred_language, "is_donor": prof is not None,
            "blood_group": prof.blood_group if prof else None}


@router.post("/register", dependencies=[Depends(rate_limit("register", 5, 3600))])
def register(body: RegisterIn, resp: Response, db: Session = Depends(get_db)):
    phone = normalize_phone(body.phone)
    if phone is None:
        raise api_error(422, "INVALID_PHONE")
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise api_error(409, "EMAIL_TAKEN")
    if body.password.lower() in {"password", "12345678", "password1", "roktoloop"} or body.password.isdigit():
        raise api_error(422, "WEAK_PASSWORD")
    staff = None
    if body.staff is not None:  # check everything before any account exists
        from .staff import id_card_bytes, usable_hospital
        card = id_card_bytes(body.staff.id_card)
        if body.staff.hospital_id:
            usable_hospital(db, body.staff.hospital_id)
        elif body.staff.new_hospital is None:
            raise api_error(422, "UNKNOWN_HOSPITAL")
        staff = (body.staff, card)
    u = User(email=email, phone=phone, full_name=body.full_name.strip(), password_hash=hash_password(body.password),
             preferred_language=body.preferred_language)
    db.add(u)
    db.flush()
    if staff is not None:
        from .staff import create_join_request
        create_join_request(db, u, *staff)
    db.commit()
    set_session(resp, u.id)
    return me_out(u, db)


@router.post("/login", dependencies=[Depends(rate_limit("login", 10, 900))])
def login(body: LoginIn, resp: Response, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if u is None or not u.is_active or not verify_password(body.password, u.password_hash):
        raise api_error(401, "INVALID_CREDENTIALS")  # same error for unknown email: no account probing
    set_session(resp, u.id)
    return me_out(u, db)


@router.post("/logout")
def logout(resp: Response):
    clear_session(resp)
    return {"ok": True}


@router.post("/logout-all")
def logout_all(resp: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Sign out on every device (e.g. after losing a phone)."""
    user.sessions_valid_after = utcnow()
    db.add(AuditLog(actor_id=user.id, action="logout_all", target=f"user:{user.id}"))
    db.commit()
    clear_session(resp)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return me_out(user, db)


@router.patch("/me")
def update_me(body: MeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.full_name:
        user.full_name = body.full_name.strip()
    if body.phone is not None:
        p = normalize_phone(body.phone)
        if p is None:
            raise api_error(422, "INVALID_PHONE")
        user.phone = p
    if body.preferred_language:
        user.preferred_language = body.preferred_language
    db.commit()
    return me_out(user, db)


@router.post("/forgot", dependencies=[Depends(rate_limit("forgot", 5, 3600))])
def forgot(body: ForgotIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if u and u.is_active:
        raw = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(token_hash=hashlib.sha256(raw.encode()).hexdigest(), user_id=u.id,
                                  expires_at=utcnow() + timedelta(minutes=30)))
        notify(db, u.id, "PASSWORD_RESET", None, link=f"{settings.frontend_origin}/reset-password?token={raw}")
        db.commit()
    return {"ok": True}  # same answer whether or not the email exists


@router.post("/reset", dependencies=[Depends(rate_limit("reset", 10, 3600))])
def reset(body: ResetIn, db: Session = Depends(get_db)):
    th = hashlib.sha256(body.token.encode()).hexdigest()
    t = db.get(PasswordResetToken, th)
    if t is None or t.used_at is not None or t.expires_at < utcnow():
        raise api_error(400, "RESET_TOKEN_INVALID")
    u = db.get(User, t.user_id)
    u.password_hash = hash_password(body.password)
    u.sessions_valid_after = utcnow()  # sign out every existing session
    t.used_at = utcnow()
    db.add(AuditLog(actor_id=u.id, action="password_reset", target=f"user:{u.id}"))
    db.commit()
    return {"ok": True}
