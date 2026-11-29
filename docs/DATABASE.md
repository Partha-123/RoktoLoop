# Database changes: directory, badges, cooldowns, registry, plans

Alembic revision `b8f0f8e4fbba` (after `b216e0683cd5`). **Non-destructive**: it only adds tables, columns, indexes and constraints, and fills new columns. No column or row is removed or rewritten.

Checked on 29 Nov 2026:
* SQLite: upgrade → downgrade → upgrade, `alembic check` reports no drift.
* PostgreSQL 18 with existing rows: upgrade, backfill checked, downgrade, upgrade.
* A copy of the local dev database (602 donors, 351 old `last_donation` dates).

The dev database was backed up to `logs/roktoloop-before-features-2026-11-29.db` before upgrading.

## Schema diff

**New tables**

| Table | Purpose | Key constraints |
| --- | --- | --- |
| `donation_types` | whole_blood, platelets (add rows for more) | PK `code` |
| `cooldown_rules` | wait days from type A to type B | PK `(from_type, to_type)`, `days BETWEEN 0 AND 730` |
| `donation_records` | one row per donation | `UNIQUE (contribution_id)`, `verification IN (verified, pending, needs_review, self_reported, revoked)`, `source IN (contribution, self_reported, admin, backfill)`, indexes `(donor_id, donated_at)`, `(donor_id, verification)`, `hospital_id` |
| `badge_definitions` | milestone / regular badges | `kind IN (milestone, regular)`, `threshold BETWEEN 1 AND 1000` |
| `badge_awards` | awarded badges and hospital counts | `UNIQUE (user_id, key)`, `count >= 0` |
| `recurring_plans` | recurring-patient plans | interval 7–180, units 1–4, lead 1–10, status check, `UNIQUE (invite_code)` |
| `plan_cycles` | one row per plan cycle | `UNIQUE (plan_id, cycle_no)` (idempotent generation) |
| `plan_pool_members` | donors in a plan's pool | PK `(plan_id, donor_id)`, status check, index `(donor_id, status)` |

**New columns**

| Table | Columns |
| --- | --- |
| `hospitals` | `facility_type`, `division`, `upazila`, `website`, `verification` (imported / suggested / verified / rejected / merged), `is_active`, `coords_approx`, `licence`, `search_key`, `merged_into_id`, `suggested_by`, `logo_url`, `logo_permission_note`, `created_at`, `updated_at`; indexes on `district`, `(division, district, upazila)`, `(is_active, verification)`, `name_en` |
| `donor_profiles` | `products` (JSON), `remind_when_eligible`, `reminded_for`, `public_id` (unique, random), `badge_visibility` (all / milestones / hidden), `rare_registry`, `rare_registry_since`, `rare_radius_km` (1–300), `rare_emergency_only`, `rare_contact_channel`; index `(rare_registry, blood_group)` |
| `blood_requests` | `product_type`, `is_rare`, `visibility` (public / restricted), `plan_id` (FK `fk_request_plan`), `pool_phase_until` |

**Backfill**
* Default donation types, cooldown rules and badge definitions are inserted.
* Each donor gets a random `public_id`.
* Hospitals get `verification` from the old `verified` flag, the OSM licence, and a search key.
* `donation_records` get:
  * a **verified** row for each completed contribution;
  * a **self-reported** whole-blood row from `donor_profiles.last_donation` when no completed contribution explains that date.

**Kept, not duplicated**
* `donor_profiles.last_donation` stays as a cache of the latest record. Eligibility is never read from it.
* `hospitals.verified` stays in sync with `verification = 'verified'`.
* The old policy value `eligibility_interval_days` is no longer used (replaced by `cooldown_rules`).

**Rollback.** `alembic downgrade b216e0683cd5` drops only what this revision added. Old data is untouched; checked on PostgreSQL.

## d52f8c1ab7e4: locations and profiles

Non-destructive. New tables `locations` (self-referencing tree, stable ids, ancestor columns, indexes on name, level +
parent, parent, district, upazila, city), `custom_locations`, `user_profiles` (one per user, ten indexed location foreign
keys), `import_batches`. New columns on `hospitals` (five location foreign keys, ownership, postcode, emergency phone,
opening hours, emergency service, ward, description) and `donor_profiles.loc_from_area`. Row-level security is on for
every new table. New columns keep server defaults so the previous release keeps working during a rollout.
PostGIS is still not needed: filters use indexed ids and distance uses the indexed bounding box.
