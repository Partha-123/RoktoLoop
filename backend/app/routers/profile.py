"""The signed-in user's own profile. Nothing here is readable by other users, except the photo,
district and bio on the public donor page when the owner switched them on."""
from __future__ import annotations

import base64
import binascii
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.blood import BLOOD_GROUPS
from roktoloop_core.cooldown import dhaka_date
from roktoloop_core.geo import snap_to_grid
from roktoloop_core.locations import SLOTS

from ..db import get_db
from ..models import CustomLocation, DonationRecord, DonorProfile, User, UserProfile, utcnow
from ..security import api_error, current_user, normalize_phone, rate_limit, require_csrf
from ..services import eligibility as elig
from ..services import locations as loc
from .auth import me_out
from .donors import profile_out

router = APIRouter(prefix="/api", tags=["profile"], dependencies=[Depends(require_csrf)])
SLOT_IDS = tuple(f"{s}_id" for s in SLOTS)
PHOTO_MAX = 200_000


def donor_status(d: DonorProfile) -> str:
    if not d.available:
        return "not_donating"
    return "paused" if d.paused_until and d.paused_until > utcnow() else "available"


def completion(u: User, p: UserProfile | None, d: DonorProfile | None) -> dict:
    checks = {"photo": bool(p and p.photo_type), "phone": bool(u.phone), "birth_date": bool(p and p.birth_date),
              "gender": bool(p and p.gender), "blood_group": d is not None, "district": bool(p and p.district_id),
              "local_area": bool(p and (p.upazila_id or p.city_corporation_id))}
    return {"percent": round(100 * sum(checks.values()) / len(checks)), "missing": [k for k, v in checks.items() if not v]}


def out(db: Session, u: User) -> dict:
    p, d = db.get(UserProfile, u.id), db.get(DonorProfile, u.id)
    rows = loc.by_ids(db, (getattr(p, k) for k in SLOT_IDS)) if p else {}
    slots = {k: getattr(p, k) if p else None for k in SLOT_IDS}
    return {"user": me_out(u, db), "username": p.username if p else None,
            "birth_date": p.birth_date.isoformat() if p and p.birth_date else None,
            "gender": p.gender if p else "", "bio": p.bio if p else "", "has_photo": bool(p and p.photo_type),
            "photo_version": int(p.updated_at.timestamp()) if p else 0,
            "location": slots, "places": {k: loc.out(rows[v]) for k, v in slots.items() if v in rows},
            "postcode": p.postcode if p else "",
            "custom": loc.custom_out(db, db.get(CustomLocation, p.custom_location_id)) if p and p.custom_location_id else None,
            "show_photo": bool(p and p.show_photo), "show_district": bool(p and p.show_district),
            "show_bio": bool(p and p.show_bio),
            "donor": (profile_out(d, db) | {"status": donor_status(d), "loc_from_area": d.loc_from_area}) if d else None,
            "completion": completion(u, p, d), "profession": u.profession,
            "profession_request": profession_request(db, u)}


def profession_request(db: Session, u: User) -> dict | None:
    """The user's waiting or last refused request to change their profession (only admins can change it)."""
    from ..models import StaffRequest
    r = db.scalar(select(StaffRequest).where(StaffRequest.user_id == u.id, StaffRequest.kind == "profession",
                                             StaffRequest.status.in_(("pending", "rejected")))
                  .order_by(StaffRequest.created_at.desc()).limit(1))
    return {"id": r.id, "status": r.status, "profession": r.job_title, "review_note": r.review_note} if r else None


@router.get("/profile")
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return out(db, user)


class DonorIn(BaseModel):
    blood_group: str
    last_donation: date | None = None
    status: str = Field(pattern="^(available|paused|not_donating)$")
    pause_days: int = Field(default=30, ge=1, le=180)


class ProfileIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str
    username: str | None = Field(default=None, pattern=r"^([a-z0-9_]{3,20})?$")
    birth_date: date | None = None
    gender: str = Field(default="", pattern="^(female|male|other|no_answer)?$")
    bio: str = Field(default="", max_length=300)
    division_id: str | None = None
    district_id: str | None = None
    upazila_id: str | None = None
    city_corporation_id: str | None = None
    thana_id: str | None = None
    municipality_id: str | None = None
    union_id: str | None = None
    ward_id: str | None = None
    village_id: str | None = None
    area_id: str | None = None
    postcode: str = Field(default="", pattern=r"^(\d{4})?$")
    custom_location_id: str | None = None
    show_photo: bool = False
    show_district: bool = False
    show_bio: bool = False
    donor: DonorIn | None = None
    move_pin: bool = False  # also move the matching point to the chosen area


@router.put("/profile", dependencies=[Depends(rate_limit("profile", 60, 3600))])
def put_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    save(db, user, body, utcnow())
    db.commit()
    return out(db, user)


def save(db: Session, user: User, body: ProfileIn, now, note: str = "profile form") -> None:
    """Everything is validated first; nothing is saved unless all of it is valid. The caller commits."""
    today = dhaka_date(now)
    phone = normalize_phone(body.phone)
    if phone is None:
        raise api_error(422, "INVALID_PHONE")
    if len(body.full_name.strip()) < 2:
        raise api_error(422, "NAME_TOO_SHORT")
    if body.birth_date and not (date(1900, 1, 1) <= body.birth_date < today):
        raise api_error(422, "INVALID_BIRTH_DATE")
    if body.username and db.scalar(select(UserProfile.user_id).where(UserProfile.username == body.username,
                                                                     UserProfile.user_id != user.id)):
        raise api_error(409, "USERNAME_TAKEN")
    slots = loc.validate_slots(db, body.model_dump(include=set(SLOT_IDS)))
    custom = db.get(CustomLocation, body.custom_location_id) if body.custom_location_id else None
    if body.custom_location_id and (custom is None or custom.user_id != user.id):
        raise api_error(422, "LOCATION_UNKNOWN", field="custom_location_id")
    if custom and custom.parent_id not in slots.values():
        raise api_error(422, "LOCATION_MISMATCH", field="custom_location_id")
    d = db.get(DonorProfile, user.id)
    if body.donor:
        if body.donor.blood_group not in BLOOD_GROUPS:
            raise api_error(422, "INVALID_BLOOD_GROUP")
        if body.donor.last_donation and body.donor.last_donation > today:
            raise api_error(422, "LAST_DONATION_IN_FUTURE")
    p = db.get(UserProfile, user.id)
    old = {k: getattr(p, k) if p else None for k in SLOT_IDS}
    point = loc.centre(db, slots)
    if body.donor and d is None and point is None:
        raise api_error(422, "LOCATION_NEEDED_FOR_DONOR")

    user.full_name, user.phone = " ".join(body.full_name.split()), phone
    if p is None:
        p = UserProfile(user_id=user.id)
        db.add(p)
    p.username, p.birth_date, p.gender, p.bio = body.username or None, body.birth_date, body.gender, body.bio.strip()
    for k, v in slots.items():
        setattr(p, k, v)
    p.custom_location_id, p.postcode = custom.id if custom else None, body.postcode
    p.show_photo, p.show_district, p.show_bio, p.updated_at = body.show_photo, body.show_district, body.show_bio, now
    db.flush()
    if body.donor:
        if d is None:
            d = DonorProfile(user_id=user.id, blood_group=body.donor.blood_group, lat=0, lon=0, loc_from_area=True)
            d.lat, d.lon = snap_to_grid(*point, 500)
            db.add(d)
        if d.blood_group != body.donor.blood_group:
            if d.rare_registry and body.donor.blood_group not in elig.programme(db)["rare_groups"]:
                d.rare_registry, d.rare_registry_since = False, None
            d.verified = False  # a changed group must be confirmed again
        d.blood_group = body.donor.blood_group
        db.flush()
        if body.donor.last_donation:
            known = {dhaka_date(x) for (x,) in db.execute(select(DonationRecord.donated_at).where(
                DonationRecord.donor_id == user.id, DonationRecord.verification != "revoked"))}
            if body.donor.last_donation not in known:
                from ..services.donations import add_self_reported
                add_self_reported(db, user, "whole_blood", body.donor.last_donation, now, note)
        elig.sync_last_donation(db, user.id)
        was = donor_status(d)
        d.available = body.donor.status != "not_donating"
        if body.donor.status == "paused":
            if was != "paused":
                d.paused_until = now + timedelta(days=body.donor.pause_days)
        else:
            d.paused_until = None
    # The matching point follows the address when it came from the address, or when the donor asks.
    if d and point and slots != old and (d.loc_from_area or body.move_pin):
        d.lat, d.lon = snap_to_grid(*point, 500)
        d.loc_from_area = True
    if d and slots["district_id"] and (slots != old or not d.area_label):
        rows = loc.by_ids(db, (slots["upazila_id"], slots["city_corporation_id"], slots["district_id"]))
        d.area_label = ", ".join(rows[i].name_en for i in (slots["upazila_id"] or slots["city_corporation_id"],
                                                           slots["district_id"]) if i in rows)[:120]
    db.flush()


class PhotoIn(BaseModel):
    data: str = Field(max_length=PHOTO_MAX * 4 // 3 + 100)  # base64, no data: prefix


def sniff(b: bytes) -> str | None:
    if b[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return "image/webp" if b[:4] == b"RIFF" and b[8:12] == b"WEBP" else None


@router.put("/profile/photo", dependencies=[Depends(rate_limit("photo", 20, 3600))])
def put_photo(body: PhotoIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = store_photo(db, user, body.data)
    db.commit()
    return {"ok": True, "photo_version": int(p.updated_at.timestamp())}


def store_photo(db: Session, user: User, data: str) -> UserProfile:
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise api_error(422, "PHOTO_INVALID")
    kind = sniff(raw)
    if kind is None or len(raw) > PHOTO_MAX:
        raise api_error(422, "PHOTO_INVALID")
    # Phone cameras write the GPS position into photos. The app re-encodes pictures, which removes
    # it; anything that still carries metadata is refused rather than stored.
    if b"Exif\x00\x00" in raw or b"eXIf" in raw or b"EXIF" in raw or b"http://ns.adobe.com/xap" in raw:
        raise api_error(422, "PHOTO_HAS_METADATA")
    p = db.get(UserProfile, user.id)
    if p is None:
        p = UserProfile(user_id=user.id)
        db.add(p)
    p.photo, p.photo_type, p.updated_at = raw, kind, utcnow()
    return p


def clear_photo(db: Session, user: User) -> None:
    p = db.get(UserProfile, user.id)
    if p:
        p.photo, p.photo_type, p.updated_at = None, "", utcnow()


@router.delete("/profile/photo")
def delete_photo(user: User = Depends(current_user), db: Session = Depends(get_db)):
    clear_photo(db, user)
    db.commit()
    return {"ok": True}


def _image(p: UserProfile) -> Response:
    return Response(p.photo, media_type=p.photo_type, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'"})


@router.get("/profile/photo")
def own_photo(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(UserProfile, user.id)
    if p is None or not p.photo_type:
        raise api_error(404, "NOT_FOUND")
    return _image(p)


@router.get("/donors/{public_id}/photo")
def public_photo(public_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Only for signed-in users, only if the donor shows both their page and their photo."""
    d = db.scalar(select(DonorProfile).join(User, User.id == DonorProfile.user_id).where(
        DonorProfile.public_id == public_id, User.is_active.is_(True)))
    p = db.get(UserProfile, d.user_id) if d else None
    if p is None or not p.photo_type or not (d.user_id == user.id or (p.show_photo and d.badge_visibility != "hidden")):
        raise api_error(404, "NOT_FOUND")
    return _image(p)
