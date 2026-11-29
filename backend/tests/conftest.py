import os
import sys
import tempfile
from pathlib import Path

# Configure BEFORE the app is imported: throwaway SQLite DB, no background worker.
# Set TEST_DATABASE_URL (e.g. postgresql+psycopg:///roktoloop_test) to run the same suite on PostgreSQL.
_tmp = tempfile.mkdtemp(prefix="roktoloop-test-")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["WORKER_ENABLED"] = "false"
os.environ["ROKTOLOOP_ENV"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-123456"
# Tests never use real provider credentials from backend/.env (it only fills unset variables).
for _k in ("VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
    os.environ[_k] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# TEST_CLOCK_SHIFT_HOURS=n shifts the app's clock, to prove tests do not depend on the hour they run at.
_shift = float(os.environ.get("TEST_CLOCK_SHIFT_HOURS", "0"))
if _shift:
    from datetime import timedelta

    import app.models as _m
    _real = _m.utcnow
    _m.utcnow = lambda: _real() + timedelta(hours=_shift)
    import jwt as _jwt  # PyJWT reads the real clock; accept tokens issued on the shifted one
    _decode = _jwt.decode
    _jwt.decode = lambda *a, **k: _decode(*a, **{**k, "leeway": 48 * 3600})
