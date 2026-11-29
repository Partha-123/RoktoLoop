"""Hosting without a long-running worker (Vercel)."""
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

import app.routers.plans as plans_mod
import app.security as sec
from app.config import _database_url
from app.db import SessionLocal
from app.models import DonorAlert
from fastapi import HTTPException
from sqlalchemy import select
from test_api import client, fresh_db, make_donor, new_request, register  # noqa: F401

SECRET = "c" * 32


def test_tick_needs_secret_and_sends_waves(monkeypatch):
    assert client().get("/api/internal/tick").status_code == 404  # disabled without a secret
    monkeypatch.setattr(plans_mod, "settings", replace(plans_mod.settings, cron_secret=SECRET))
    c = client()
    assert c.get("/api/internal/tick", headers={"authorization": "Bearer wrong"}).status_code == 404
    make_donor("d1@test.bd", "01711111111")
    r = client()
    register(r, "r@test.bd", "01811111111")
    rid = new_request(r, units=1).json()["id"]
    for _ in range(2):  # running twice never alerts a donor twice
        out = c.get("/api/internal/tick", headers={"authorization": f"Bearer {SECRET}"})
        assert out.status_code == 200, out.text
    with SessionLocal() as db:
        assert len(db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid)).all()) == 1


def test_shared_rate_limit_counts_in_database():
    for _ in range(3):
        sec.shared_rate_check("login:1.2.3.4", 3, 86400)
    with pytest.raises(HTTPException) as e:
        sec.shared_rate_check("login:1.2.3.4", 3, 86400)
    assert e.value.status_code == 429
    sec.shared_rate_check("login:5.6.7.8", 3, 86400)


def test_postgres_url_from_integration(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("POSTGRES_URL", "postgres://u:p%40w@h:6543/postgres?sslmode=require&supa=base-pooler.x")
    assert _database_url() == "postgresql+psycopg://u:p%40w@h:6543/postgres?sslmode=require"


@pytest.mark.parametrize("missing", ["CRON_SECRET", "SECRET_KEY", "POSTGRES_URL", "ROKTOLOOP_ENV"])
def test_vercel_refuses_to_start_with_unsafe_config(missing):
    env = {"PATH": os.environ["PATH"], "VERCEL": "1", "ROKTOLOOP_ENV": "production", "SECRET_KEY": "s" * 40,
           "PHONE_HASH_SALT": "x" * 20, "CRON_SECRET": SECRET, "POSTGRES_URL": "postgres://u:p@h/db", "DATABASE_URL": ""}
    root = Path(__file__).resolve().parents[2]
    run = lambda e: subprocess.run([sys.executable, "-c",  # noqa: E731
        "import os; os.environ.setdefault('X','1'); import app.config"], cwd=root / "backend", env=e, capture_output=True)
    assert run(env).returncode == 0
    env[missing] = ""
    assert run(env).returncode != 0


def test_root_requirements_match_backend():
    root = Path(__file__).resolve().parents[2]
    assert (root / "requirements.txt").read_text().split("\n", 1)[1] == (root / "backend/requirements.txt").read_text()
