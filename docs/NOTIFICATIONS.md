# Notifications and donor fatigue protection

**Code:** `backend/app/services/notify.py` (channels, outbox), `backend/roktoloop_core/fatigue.py` (who may be alerted), `backend/roktoloop_core/messages.py` (bn/en text) · **Tests:** `test_api.py`, `test_push.py`, `test_core.py`

## How a notification travels

1. Something happens (a QDPA wave, a pledge, a confirmation, fulfilment, cancellation, expiry, a password reset).
2. In the **same database transaction**, a `notifications` row is written in the recipient's language (outbox pattern). If the change rolls back, so does the notification.
3. The background worker delivers queued rows on each channel and records the result per channel: `sent`, `skipped` (channel not configured), `no_subscription`, or `failed` (retried up to 5 times).

Nothing is shown as sent unless the provider accepted it.

## Channels

| Channel | Cost | State | Setup |
| --- | --- | --- | --- |
| In-app (bell + inbox) | free | **Working** | none |
| Web push (Android Chrome, desktop browsers; iPhone only for a site added to the Home Screen) | free | Server side **proven by test** (VAPID signature verified, payload decrypted); not yet tried in a real browser | `python scripts/gen_vapid.py` → `VAPID_*` in `backend/.env`; donor taps "Turn on alerts" on their profile |
| Email | free tiers exist | **Not configured** (logged as `skipped`) | set `SMTP_*` |
| SMS | paid in Bangladesh | **Not included** | — |

**Without SMS:** the requester's phone number is shown to donors as soon as they pledge, and the donor's number to the requester, so coordination continues by phone call as people already do. Volunteers are notified when a request escalates.

## Events that notify

| Event | Who |
| --- | --- |
| New alert wave | each alerted donor (`ALERT_NEW`) |
| A donor pledges / changes / cancels | the requester |
| Requester confirms or marks donated | that donor |
| Request partly filled, fully filled | requester; pending donors when no longer needed |
| Request cancelled or expired | everyone with an active pledge |
| Request escalated (no donors left) | volunteers and admins |
| Request flagged by AI-3 for review | volunteers and admins |
| Password reset | that user (link) |
| Badge earned, donation verified or withdrawn | that donor (`BADGE_EARNED`, `DONATION_VERIFIED`, `DONATION_REVOKED`) |
| Waiting period over (opt-in, once per period) | that donor (`COOLDOWN_ENDED`) |
| Hospital suggested; suggestion approved or rejected | admins; the person who suggested it |
| Rare group or few donors: search widened (once per request) | requester (`REQUEST_RARE_WIDENING`) |
| Recurring cycle opened or missed; donor joined the pool | requester (`PLAN_CYCLE_CREATED`, `PLAN_CYCLE_MISSED`, `POOL_DONOR_JOINED`) |
| Completed donation needs review | admins (`DONATION_NEEDS_REVIEW`) |

**Waiting periods are checked twice.** Donors in a waiting period are never selected for a wave. Every queued `ALERT_NEW`, including retries, is checked again just before delivery; if the donor has since donated or opted out, it is not sent (marked `suppressed`) and is hidden from the inbox. See [COOLDOWNS.md](COOLDOWNS.md).

When a request is fully confirmed, QDPA stops at once (`QUOTA_MET`): no more waves are sent for it.

## Donor fatigue protection (no spam)

Checked before **every** alert (`fatigue.can_alert`):

| Rule | Default | Donor control |
| --- | --- | --- |
| Opt out of all alerts | — | yes (profile) |
| Pause alerts until a date | — | yes |
| "I'm not available now" | — | yes |
| Quiet hours 23:00–07:00 (Bangladesh time) | on | critical requests at night only if the donor agreed |
| Max alerts per 24 h | 2 | donor can set lower |
| Max alerts per 30 days | 6 | donor can set lower |
| Minimum gap between alerts | 2 h | — |
| Not eligible yet (last donation < 120 days ago) | skipped entirely | update last donation date |
| Same request twice | never | — |

Admins can change the defaults in Admin → Alert policy (stored in the database, audited). QDPA itself is the biggest protection: it alerts small groups in waves and stops when enough bags are confirmed, instead of alerting everyone at once. In simulation it sends about 4–5× fewer alerts per filled request than broadcasting in Dhaka (much less difference in a small town); see `simulation/RESULTS.md`.
