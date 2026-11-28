"""Blood request creation, AI-1 extraction, AI-3 checks, serialization."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.ai.dedup import DedupConfig, RequestRecord, Risk, assess
from roktoloop_core.ai.extraction import Hospital as XHospital, RuleExtractor, validate_fields
from roktoloop_core.blood import BLOOD_GROUPS, normalize_group
from roktoloop_core.contributions import ContributionError
from roktoloop_core.geo import distance_band, haversine_km
from roktoloop_core.policy_types import Urgency

from ..models import BloodRequest, Hospital, User
from ..security import mask_phones_in_text, normalize_phone, phone_hash
from .notify import notify

BD_OFFSET = timedelta(hours=6)  # Asia/Dhaka, no DST


def to_local(dt: datetime) -> datetime:
    return dt + BD_OFFSET


def from_local(dt: datetime) -> datetime:
    return dt - BD_OFFSET


def extract(db: Session, text: str, now_utc: datetime) -> dict:
    hospitals = [XHospital(h.id, h.name_en, h.name_bn, h.area, h.lat, h.lon, tuple(h.aliases or ()))
                 for h in db.scalars(select(Hospital).where(Hospital.is_active.is_(True),
                                                            Hospital.verification.in_(("imported", "suggested",
                                                                                       "verified"))))]
    local_now = to_local(now_utc)
    res = RuleExtractor().extract(text, local_now, hospitals)
    errors = validate_fields(res, local_now, hospitals)
    fields = {}
    for name, f in res.fields.items():
        v = f.value
        if name == "deadline" and v is not None:
            v = from_local(v).isoformat() + "Z"
        elif isinstance(v, Urgency):
            v = v.value
        fields[name] = {"value": v, "confidence": f.confidence, "evidence": f.evidence}
    names = {h.id: (h.name_en, h.name_bn) for h in db.scalars(select(Hospital).where(
        Hospital.id.in_([hid for hid, _ in res.hospital_candidates])))} if res.hospital_candidates else {}
    return {"language": res.language, "fields": fields, "missing": res.missing, "uncertain": res.uncertain,
            "errors": errors, "engine": "rules",
            "hospital_candidates": [{"id": hid, "score": s, "name_en": names.get(hid, ("", ""))[0],
                                     "name_bn": names.get(hid, ("", ""))[1]} for hid, s in res.hospital_candidates]}


def create_request(db: Session, *, user: User, blood_group: str, units: int, hospital_id: str, deadline: datetime,
                   urgency: str, contact_phone: str, note: str, source_text: str, language: str,
                   now: datetime, confirm_not_duplicate: bool = False, product_type: str = "whole_blood") -> BloodRequest:
    try:
        group = normalize_group(blood_group)
    except ValueError as e:
        raise ContributionError("INVALID_BLOOD_GROUP") from e
    if not 1 <= units <= 10:
        raise ContributionError("INVALID_UNITS")
    hosp = db.get(Hospital, hospital_id)
    if hosp is None or not hosp.is_active or hosp.verification in ("rejected", "merged"):
        raise ContributionError("UNKNOWN_HOSPITAL")
    from .eligibility import active_products
    if product_type not in active_products(db):
        raise ContributionError("UNKNOWN_DONATION_TYPE")
    if deadline < now + timedelta(minutes=30):
        raise ContributionError("DEADLINE_TOO_SOON")
    if deadline > now + timedelta(days=14):
        raise ContributionError("DEADLINE_TOO_FAR")
    if urgency not in {u.value for u in Urgency}:
        raise ContributionError("INVALID_URGENCY")
    phone = normalize_phone(contact_phone)
    if phone is None:
        raise ContributionError("INVALID_PHONE")
    ph = phone_hash(phone)
    clean_text = mask_phones_in_text(source_text or "")[:1000]

    recent = db.scalars(select(BloodRequest).where(BloodRequest.created_at >= now - timedelta(hours=48))).all()
    records = [RequestRecord(r.id, r.phone_hash, r.blood_group, r.hospital_id, r.required_units, r.created_at,
                             r.deadline, r.source_text or f"{r.blood_group} {r.required_units} {r.hospital_id}",
                             open=r.status in ("open", "partially_matched", "matched", "escalated"))
               for r in recent]
    new_rec = RequestRecord("new", ph, group, hospital_id, units, now, deadline,
                            clean_text or f"{group} {units} {hospital_id}")
    trust = assess(new_rec, records, now, DedupConfig())
    strong_same_phone = [d for d in trust.duplicates if "SAME_PHONE" in d.reasons and d.score >= 0.8]
    if strong_same_phone and not confirm_not_duplicate:
        raise ContributionError("REQUEST_DUPLICATE", existing=[d.other_id for d in strong_same_phone])

    req = BloodRequest(requester_id=user.id, hospital_id=hospital_id, blood_group=group, required_units=units,
                       urgency=urgency, deadline=deadline, contact_phone=phone, phone_hash=ph,
                       patient_note=(note or "")[:300], source_text=clean_text, language=language[:10],
                       risk_level=trust.risk.value, risk_reasons=trust.reasons,
                       duplicate_of=[d.other_id for d in trust.duplicates],
                       review_state="needs_review" if trust.needs_review else "none",
                       created_at=now, updated_at=now, next_check_at=now, product_type=product_type)
    db.add(req)
    db.flush()
    if trust.risk is not Risk.LOW:
        for (uid_,) in db.execute(select(User.id).where(User.role.in_(("admin", "volunteer")), User.is_active.is_(True))):
            notify(db, uid_, "REQUEST_FLAGGED", req.id, reasons=", ".join(trust.reasons))
    return req


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def public_request(r: BloodRequest, viewer_lat: float | None = None, viewer_lon: float | None = None) -> dict:
    """Safe for anyone: no phone, no requester identity, no exact patient data."""
    h = r.hospital
    d = {
        "id": r.id, "blood_group": r.blood_group, "required_units": r.required_units, "urgency": r.urgency,
        "deadline": iso(r.deadline), "status": r.status, "fulfillment_status": r.fulfillment_status,
        "confirmed_units": r.confirmed_units, "pending_units": r.pending_units,
        "remaining_units": max(0, r.required_units - r.confirmed_units),
        "open_units": max(0, r.required_units - r.confirmed_units - r.pending_units),
        "verified": r.verified, "note": r.patient_note, "created_at": iso(r.created_at),
        "product_type": r.product_type, "is_rare": r.is_rare, "restricted": r.visibility == "restricted",
        "recurring": r.plan_id is not None,
        "patient_label": (r.plan.patient_alias if r.plan is not None else None) if r.plan_id else None,
        "hospital": {"id": h.id, "name_en": h.name_en, "name_bn": h.name_bn, "area": h.area, "district": h.district,
                     "lat": h.lat, "lon": h.lon, "verified": h.verification == "verified",
                     "verification": h.verification, "coords_approx": h.coords_approx},
    }
    if viewer_lat is not None and viewer_lon is not None:
        d["distance_band"] = distance_band(haversine_km(viewer_lat, viewer_lon, h.lat, h.lon))
    return d


def valid_group(g: str) -> bool:
    return g in BLOOD_GROUPS
