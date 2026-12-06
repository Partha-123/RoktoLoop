"""Admins can read and correct a user's profile. Every view and change is audited (field names, never the
values). An admin can't change the email or password, switch on public visibility, move the donor's own map
pin, or turn someone into a donor: those stay the owner's choice."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, DonorProfile, User, UserProfile, utcnow
from ..security import api_error, require_csrf, require_roles
from ..services.requests import iso
from . import profile as own

router = APIRouter(prefix="/api/admin/users", tags=["admin-profiles"], dependencies=[Depends(require_csrf)])
admin_only = require_roles("admin")


def target(uid: str, db: Session = Depends(get_db), _: User = Depends(admin_only)) -> User:
    u = db.get(User, uid)
    if u is None:
        raise api_error(404, "NOT_FOUND")
    return u


def full(db: Session, u: User) -> dict:
    return own.out(db, u) | {"account": {"is_active": u.is_active, "is_demo": u.is_demo, "created_at": iso(u.created_at)}}


def log(db: Session, admin: User, action: str, u: User, **detail) -> None:
    db.add(AuditLog(actor_id=admin.id, action=action, target=f"user:{u.id}", detail=detail))


@router.get("/{uid}/profile")
def view(u: User = Depends(target), admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    log(db, admin, "view_profile", u)
    db.commit()
    return full(db, u)


class AdminProfileIn(own.ProfileIn):
    base_version: int  # the photo_version the form was opened with
    profession: str | None = Field(default=None, max_length=80)  # only admins can set it


def flat(p: dict) -> dict:
    return ({k: p["user"][k] for k in ("full_name", "phone")} | p["location"] | {k: p[k] for k in ("username", "birth_date", "gender", "bio", "postcode")}
            | {"custom": p["custom"] and p["custom"]["id"], "profession": p["profession"]}
            | {k: p["donor"][k] for k in ("blood_group", "last_donation", "status") if p["donor"]})


@router.put("/{uid}/profile")
def edit(body: AdminProfileIn, u: User = Depends(target), admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    p = db.get(UserProfile, u.id)
    before = own.out(db, u)
    if body.base_version != before["photo_version"]:
        raise api_error(409, "PROFILE_CHANGED")  # the owner (or another admin) saved in the meantime
    body.show_photo, body.show_district, body.show_bio = (bool(p and getattr(p, k)) for k in ("show_photo", "show_district", "show_bio"))
    body.move_pin = False
    if db.get(DonorProfile, u.id) is None:
        body.donor = None
    own.save(db, u, body, utcnow(), note="admin edit")
    if body.profession is not None:
        u.profession = body.profession.strip()
    was, now = flat(before), flat(own.out(db, u))
    log(db, admin, "edit_profile", u, fields=sorted(k for k in now if now[k] != was.get(k)))
    db.commit()
    return full(db, u)


@router.get("/{uid}/photo")
def photo(u: User = Depends(target), db: Session = Depends(get_db)):
    p = db.get(UserProfile, u.id)
    if p is None or not p.photo_type:
        raise api_error(404, "NOT_FOUND")
    return own._image(p)


@router.put("/{uid}/photo")
def set_photo(body: own.PhotoIn, u: User = Depends(target), admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    p = own.store_photo(db, u, body.data)
    log(db, admin, "edit_profile", u, fields=["photo"])
    db.commit()
    return {"ok": True, "photo_version": int(p.updated_at.timestamp())}


@router.delete("/{uid}/photo")
def remove_photo(u: User = Depends(target), admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    own.clear_photo(db, u)
    log(db, admin, "edit_profile", u, fields=["photo"])
    db.commit()
    return {"ok": True}
