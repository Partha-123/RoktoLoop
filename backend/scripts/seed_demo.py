"""Create demo accounts and SYNTHETIC donors for local testing.

    python scripts/seed_demo.py --admin-email you@example.com --admin-password '...'

Refuses to run when ROKTOLOOP_ENV=production. Demo donors are marked is_demo,
named "Demo Donor N", and placed randomly (snapped to a 500 m grid) around the
imported hospitals. They are not real people. Run import_hospitals_osm.py first.
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.models import DonorProfile, Hospital, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from roktoloop_core.geo import snap_to_grid  # noqa: E402
from app.models import utcnow as _utcnow  # noqa: E402

# ASSUMPTION: approximate ABO/Rh shares; replace with a cited Bangladeshi source for the report.
SHARES = {"B+": 0.32, "O+": 0.30, "A+": 0.23, "AB+": 0.09, "B-": 0.02, "O-": 0.02, "A-": 0.015, "AB-": 0.005}
DEMO_PASSWORD = "demo-pass-2026"


def user(db, email, name, phone, role="member", lang="bn", password=DEMO_PASSWORD, demo=True, hospital_id=None):
    u = db.scalar(select(User).where(User.email == email))
    if u is None:
        u = User(email=email, full_name=name, phone=phone, password_hash=hash_password(password), role=role,
                 preferred_language=lang, is_demo=demo, hospital_id=hospital_id)
        db.add(u)
        db.flush()
    return u


def main() -> None:
    if settings.is_prod:
        sys.exit("Refusing to seed demo data in production.")
    ap = argparse.ArgumentParser()
    ap.add_argument("--admin-email", required=True)
    ap.add_argument("--admin-password", required=True)
    ap.add_argument("--donors", type=int, default=600)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    if len(a.admin_password) < 10:
        sys.exit("Admin password must be at least 10 characters.")
    rng = random.Random(a.seed)
    init_db()
    with SessionLocal() as db:
        hospitals = db.scalars(select(Hospital)).all()
        if not hospitals:
            sys.exit("No hospitals yet. Run: python scripts/import_hospitals_osm.py")
        user(db, a.admin_email.lower(), "RoktoLoop Admin", "01700000001", role="admin", lang="en",
             password=a.admin_password, demo=False)
        user(db, "requester@demo.roktoloop.test", "Demo Requester", "01700000002")
        user(db, "volunteer@demo.roktoloop.test", "Demo Volunteer", "01700000003", role="volunteer")
        user(db, "staff@demo.roktoloop.test", "Demo Hospital Staff", "01700000004", role="hospital_staff",
             hospital_id=hospitals[0].id)
        donor_me = user(db, "donor@demo.roktoloop.test", "Demo Donor", "01700000005")
        groups, weights = zip(*SHARES.items())
        anchor = hospitals[0]
        if db.get(DonorProfile, donor_me.id) is None:
            lat, lon = snap_to_grid(anchor.lat + 0.01, anchor.lon + 0.01)
            db.add(DonorProfile(user_id=donor_me.id, blood_group="A+", lat=lat, lon=lon, area_label=anchor.area,
                                allow_critical_at_night=True))
        existing = db.scalar(select(User.id).where(User.email == "demo1@donors.roktoloop.test"))
        if existing is None:
            for i in range(1, a.donors + 1):
                h = rng.choice(hospitals)
                r_km, ang = 8 * math.sqrt(rng.random()), rng.random() * 2 * math.pi
                lat = h.lat + (r_km / 111.32) * math.cos(ang)
                lon = h.lon + (r_km / (111.32 * math.cos(math.radians(h.lat)))) * math.sin(ang)
                lat, lon = snap_to_grid(lat, lon)
                u = user(db, f"demo{i}@donors.roktoloop.test", f"Demo Donor {i}", f"0171{i:07d}")
                last = _utcnow() - timedelta(days=rng.randint(20, 500)) if rng.random() < 0.6 else None
                db.add(DonorProfile(user_id=u.id, blood_group=rng.choices(groups, weights)[0], lat=lat, lon=lon,
                                    area_label=h.area, last_donation=last, available=rng.random() < 0.9,
                                    allow_critical_at_night=rng.random() < 0.3))
        db.commit()
    print("Demo data ready. Demo accounts (password: %s):" % DEMO_PASSWORD)
    for e in ("requester", "donor", "volunteer", "staff"):
        print(f"  {e}@demo.roktoloop.test")
    print(f"Admin: {a.admin_email}")


if __name__ == "__main__":
    main()
