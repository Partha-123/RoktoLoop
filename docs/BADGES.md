# Badges and achievements

## Verified donations only

Badges are calculated from `donation_records` rows with `verification = 'verified'`. A record is created when a contribution reaches **Completed**.

| How the donation was recorded | Record | Badges | Cooldown |
| --- | --- | --- | --- |
| Requester, the hospital's staff or an admin marks the contribution completed | `verified`, `verified_by` = that person | yes | yes |
| Same, but the donor already has another donation inside the waiting period for that product (for example two completions on the same day) | `needs_review`, admins are notified | no, until an admin verifies it | yes |
| Donor adds a past donation themselves (profile or "My donations") | `self_reported` | **never** | yes |
| Admin revokes a record (for example "did not happen") | `revoked` | removed | no |
| Contribution cancelled, rejected or expired | no record | no | no |

**Anti-farming.**
* A donor can never complete or verify their own donation. Contribution transitions don't allow it, and the admin endpoint refuses `CANNOT_VERIFY_OWN_DONATION`.
* A donor can't pledge to their own request.
* Waiting periods block a second pledge.
* Duplicate completions go to review.
* Status changes are rate-limited (60 per hour per IP).
* Every award, count change and revocation is written to `audit_log` (`badge_award`, `badge_count`, `badge_revoke`, `donation_verified`, `donation_revoked`).

**Backfill.** The migration created one verified record for every contribution that was already completed (`source = backfill`, `verified_by` taken from the contribution history). It also created one self-reported whole-blood record from each donor's old `last_donation` date when no completed contribution explained it. Nothing was deleted.

## Badge rules

* **Milestones.** These come from the `badge_definitions` table and admins can edit threshold, names and on/off.

  | Donations | English | Bangla |
  | --- | --- | --- |
  | 1 | First drop | প্রথম ফোঁটা |
  | 3 | Three lives | তিন জীবন |
  | 5 | Steady giver | নিয়মিত দাতা |
  | 10 | Ten-time hero | দশবারের নায়ক |
  | 25 | Lifeline | জীবনরেখা |
  | 50 | Legend | কিংবদন্তি |

* **Regular donor** (নিয়মিত সঙ্গী): 3 verified donations made through recurring-patient plans (configurable).
* **Hospital badges.** The first verified donation at a hospital creates that hospital's badge with count 1. Each further verified donation there adds 1. Each different hospital is a different badge.
* **Revocation.** Counts go down. At 0 the badge row is kept for history with `revoked_at`, and the donor no longer shows it.

Awarding is **idempotent and transactional**. `recompute_badges` compares what the verified records say with the stored awards and applies only the differences, under a row lock on the donor (`SELECT … FOR UPDATE` on PostgreSQL, `BEGIN IMMEDIATE` on SQLite). A `UNIQUE (user_id, key)` constraint stops duplicates even if two completions race. Tested: six threads recomputing at once give exactly one award.

## Hospital badge design: no real logos by default

Real hospital logos are trademarks. RoktoLoop does **not** copy, scrape or embed them. Each hospital badge is generated instead:

* a hexagon in RoktoLoop's style;
* a monogram of up to 3 initials from the distinctive words of the name ("Bangabandhu Sheikh Mujib Medical University" → BSM);
* a colour and pattern (rings, stripes, dots, chevrons, grid or waves) derived from a hash of the hospital id, so the same hospital always looks the same and different hospitals almost always differ;
* the donation count in a circle.

Admins can add a `logo_url` **only together with a permission record** (`logo_permission_note`: who agreed, when). The API refuses a logo without it (`LOGO_PERMISSION_REQUIRED`) and accepts only `https://` addresses. If a logo is set, the badge shows it instead of the monogram.

The component (`frontend/src/components/BadgeArt.tsx`) is an SVG with `role="img"` and a full label such as "Delta Hospital badge, 2 donations" (Bangla: "ডেল্টা হাসপাতাল ব্যাজ, ২টি রক্তদান"). It is readable from 40 px and uses fixed colours that work on light and dark backgrounds.

## Where badges appear

* **Dashboard → My achievements.** Milestone badges (locked ones greyed), progress to the next one ("2 more to earn Three lives"), and the hospital collection. A celebration dialog appears once for new badges; its animation is turned off for people who prefer reduced motion. An in-app (and push) notification `BADGE_EARNED` is also sent.
* **Public donor profile** `/donors/<random id>`.
  * Logged-in users only.
  * It shows the first name, "donor since", the verified donation count and badges.
  * **Never** phone, email, location, area or full name.
  * Who can see it is the donor's choice:
    * *milestone badges only* (default);
    * *all badges*, which reveals the hospitals where they gave;
    * *nobody*.
  * The API sends `X-Robots-Tag: noindex, nofollow` and the page adds a `robots` noindex meta tag.
  * The id is random (`public_id`), not the user id.
* **Shareable image card**: not built. Sharing is a "copy profile link" button, which respects the visibility setting.

## API

| | |
| --- | --- |
| `GET /api/me/badges`, `POST /api/me/badges/seen` | my badges, mark celebrations seen |
| `GET /api/badges/definitions` | milestone definitions |
| `GET /api/donors/{public_id}/profile` | public profile (privacy-filtered) |
| `PATCH /api/donor/preferences` | `badge_visibility` |
| `GET /api/admin/donations`, `POST /api/admin/donations/{id}` | review queue, verify or revoke |
| `GET /api/admin/users/{id}/badges`, `GET/PATCH /api/admin/badges/{code}` | award history, definitions |
