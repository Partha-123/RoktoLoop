"""Settings from environment variables (see .env.example). No secrets in code."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv() -> None:
    env = Path(__file__).resolve().parents[1] / ".env"
    if os.environ.get("VERCEL") or not env.exists():  # hosted: settings come only from the platform
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


def _database_url() -> str:
    """DATABASE_URL, or the POSTGRES_URL that Vercel's database integration sets."""
    from urllib.parse import parse_qsl, urlencode
    url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or "sqlite:///./roktoloop.db"
    if url.startswith(("postgres://", "postgresql://")):
        # Drop pooler hints (e.g. supa=, pgbouncer=) that libpq does not understand.
        base, _, query = url.partition("?")
        keep = [(k, v) for k, v in parse_qsl(query) if k in {"sslmode", "options", "channel_binding"}]
        url = "postgresql+psycopg://" + base.split("://", 1)[1] + ("?" + urlencode(keep) if keep else "")
    return url


@dataclass(frozen=True)
class Settings:
    env: str = os.environ.get("ROKTOLOOP_ENV", "development")
    database_url: str = _database_url()
    serverless: bool = bool(os.environ.get("VERCEL"))  # set by Vercel: no worker, many instances
    secret_key: str = os.environ.get("SECRET_KEY", "")
    phone_hash_salt: str = os.environ.get("PHONE_HASH_SALT", "dev-salt")
    frontend_origin: str = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173")
    # Shared secret between the website's /api proxy and the API (see deploy/). Empty = no trusted proxy.
    proxy_secret: str = os.environ.get("PROXY_SECRET", "")
    # Optional: lets a free external cron call POST /api/internal/scheduler. Empty = endpoint disabled.
    cron_secret: str = os.environ.get("CRON_SECRET", "")
    demo_mode: bool = _bool("DEMO_MODE", True)
    worker_enabled: bool = _bool("WORKER_ENABLED", True)
    worker_interval: float = float(os.environ.get("WORKER_INTERVAL_SECONDS", "15"))
    token_minutes: int = int(os.environ.get("TOKEN_MINUTES", str(60 * 24 * 7)))
    smtp_host: str = os.environ.get("SMTP_HOST", "")
    smtp_port: int = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user: str = os.environ.get("SMTP_USER", "")
    smtp_password: str = os.environ.get("SMTP_PASSWORD", "")
    smtp_from: str = os.environ.get("SMTP_FROM", "RoktoLoop <no-reply@example.com>")
    vapid_public: str = os.environ.get("VAPID_PUBLIC_KEY", "")
    vapid_private: str = os.environ.get("VAPID_PRIVATE_KEY", "")
    vapid_subject: str = os.environ.get("VAPID_SUBJECT", "mailto:admin@example.com")

    @property
    def is_prod(self) -> bool:
        return self.env == "production"

    def checked(self) -> "Settings":
        if self.is_prod and (len(self.secret_key) < 32 or self.phone_hash_salt == "dev-salt"):
            raise RuntimeError("SECRET_KEY (32+ chars) and PHONE_HASH_SALT must be set in production")
        if self.is_prod and self.database_url.startswith("sqlite"):
            raise RuntimeError("A PostgreSQL DATABASE_URL (or POSTGRES_URL) must be set in production")
        if self.serverless and not self.is_prod:
            raise RuntimeError("ROKTOLOOP_ENV=production must be set on Vercel")
        if self.is_prod and self.serverless and len(self.cron_secret) < 24:
            raise RuntimeError("CRON_SECRET (24+ chars) must be set on Vercel (it drives the alert worker)")
        if self.is_prod and not self.serverless and len(self.proxy_secret) < 24:
            raise RuntimeError("PROXY_SECRET (24+ chars) must be set in production (shared with the website's /api proxy)")
        return self


settings = Settings().checked()
# Development fallback key: random per process, so tokens die on restart (never used in prod).
SECRET = settings.secret_key or os.urandom(32).hex()
