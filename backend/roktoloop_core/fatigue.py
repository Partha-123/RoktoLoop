"""Donor fatigue protection: who may be alerted right now.

Declining a request never counts against a donor. Only alerts *received*
count toward the budget, and the donor's own settings always win.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from .policy_types import Urgency


@dataclass(frozen=True)
class FatigueConfig:
    max_alerts_24h: int = 2
    max_alerts_30d: int = 6
    min_gap_minutes: int = 120          # never two alerts closer than this
    quiet_start: time = time(23, 0)
    quiet_end: time = time(7, 0)


@dataclass(frozen=True)
class DonorAlertPrefs:
    alerts_enabled: bool = True          # opt-out switch
    allow_critical_at_night: bool = False
    max_alerts_24h: int | None = None    # donor may set lower than system
    max_alerts_30d: int | None = None
    paused_until: datetime | None = None # "snooze" / travelling / unwell


@dataclass
class DonorAlertHistory:
    alert_times: list[datetime] = field(default_factory=list)

    def count_since(self, since: datetime) -> int:
        return sum(1 for t in self.alert_times if t >= since)

    def last(self) -> datetime | None:
        return max(self.alert_times) if self.alert_times else None


def _in_quiet_hours(now: datetime, cfg: FatigueConfig) -> bool:
    t = now.time()
    if cfg.quiet_start <= cfg.quiet_end:
        return cfg.quiet_start <= t < cfg.quiet_end
    return t >= cfg.quiet_start or t < cfg.quiet_end


def quiet_hours_end(now_local: datetime, cfg: FatigueConfig = FatigueConfig()) -> datetime | None:
    """If `now_local` is inside quiet hours, return the local time they end; else None."""
    if not _in_quiet_hours(now_local, cfg):
        return None
    end = now_local.replace(hour=cfg.quiet_end.hour, minute=cfg.quiet_end.minute, second=0, microsecond=0)
    return end if end > now_local else end + timedelta(days=1)


def can_alert(
    *,
    now: datetime,
    urgency: Urgency,
    prefs: DonorAlertPrefs,
    history: DonorAlertHistory,
    cfg: FatigueConfig = FatigueConfig(),
) -> tuple[bool, str | None]:
    """Return (allowed, blocking_reason_code)."""
    if not prefs.alerts_enabled:
        return False, "FATIGUE_OPTED_OUT"
    if prefs.paused_until and now < prefs.paused_until:
        return False, "FATIGUE_PAUSED"
    if _in_quiet_hours(now, cfg) and not (urgency is Urgency.CRITICAL and prefs.allow_critical_at_night):
        return False, "FATIGUE_QUIET_HOURS"

    cap24 = min(cfg.max_alerts_24h, prefs.max_alerts_24h or cfg.max_alerts_24h)
    cap30 = min(cfg.max_alerts_30d, prefs.max_alerts_30d or cfg.max_alerts_30d)
    if history.count_since(now - timedelta(hours=24)) >= cap24:
        return False, "FATIGUE_DAILY_LIMIT"
    if history.count_since(now - timedelta(days=30)) >= cap30:
        return False, "FATIGUE_MONTHLY_LIMIT"
    last = history.last()
    if last and now - last < timedelta(minutes=cfg.min_gap_minutes):
        return False, "FATIGUE_TOO_SOON"
    return True, None
