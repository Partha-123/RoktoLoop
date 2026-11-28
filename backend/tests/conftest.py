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
