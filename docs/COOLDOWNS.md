# Donation types and waiting periods (cooldowns)

> **The default numbers below must be reviewed against official Bangladesh / WHO blood-donation guidance before real use.** The admin screen shows the same warning.

## Types

Types live in the `donation_types` table: `whole_blood` (সম্পূর্ণ রক্ত) and `platelets` (প্লাটিলেট). Another type, such as plasma, is a new row plus new rules. No code change is needed.

* Requests have a `product_type` (default whole blood).
* Donors choose what they give (`donor_profiles.products`, default whole blood only).
* Platelet matching defaults to the **same ABO and RhD group only**, a conservative choice. Admins can switch to the red-cell compatibility table (Admin → Cooldowns & rare groups).

## Default waiting periods (`cooldown_rules`, admin-editable)

| After a donation of | before giving | wait (days) | Where the number comes from |
| --- | --- | --- | --- |
| Whole blood | whole blood | **90** | project owner's specification |
| Platelets | platelets | **14** | project owner's example |
| Whole blood | platelets | 90 | placeholder, chosen to be conservative |
| Platelets | whole blood | 28 | placeholder |

If a combination has no rule, the strictest rule that ends in the requested type is used, so an unknown case never makes someone eligible early.

**Conflicts found while checking (29 Nov 2026), to resolve with the supervisor:**

* A Bangladeshi journal article on donor selection says whole blood can be given at minimum intervals of **4 months for men and 6 months for women**. It also says platelet apheresis needs at least **4 weeks** and plasmapheresis 2 weeks, and that Bangladesh generally follows WHO with small changes. The article is not consistent on the female interval.
  Source: Northern International Medical College Journal, https://banglajol.info/index.php/NIMCJ/article/view/86514/56265
* WHO, *Blood donor selection: guidelines on assessing donor suitability for blood donation* (2012), is the reference most national rules build on.
  Source: https://www.ncbi.nlm.nih.gov/books/NBK138219/
* The **official** table to verify is the DGHS National Safe Blood Transfusion Programme's donor selection SOP. I did not find its interval table online.

The earlier build used one fixed 120-day interval. It is replaced by these rules; the old `eligibility_interval_days` policy value is no longer read.

## How eligibility is computed

Every non-revoked record counts (verified, waiting for confirmation, under review, self-reported). For each type X:

`next_eligible[X] = max over records (donation date + wait[record type → X])`

Dates are **Bangladesh calendar dates (Asia/Dhaka, UTC+6)**: a donation at 02:00 Dhaka time on 2 March is a 2 March donation, even though it is still 1 March in UTC.

Events and their effect:

| Event | Effect |
| --- | --- |
| Completed contribution | record created, waiting period starts |
| Cancelled, rejected or expired contribution | nothing (no waiting period) |
| Self-reported past donation added, edited or removed | eligibility recalculated at once |
| Admin revokes a record | it stops counting |

`donor_profiles.last_donation` is kept only as a cache of the latest record (it was reconciled into `donation_records`, not duplicated). Saving a date in the old profile field creates a self-reported record.

## No alerts during a waiting period (defence in depth)

1. **Matching** (`services/matching.py: eligible_candidates`). Donors not opted in to the type, or inside a waiting period for it, are removed before QDPA counts or ranks anyone. Wave sizes and "remaining donors" therefore use the filtered pool.
2. **At donation time.** When a donation is recorded, the donor's unanswered alerts on other open requests for types they now have to wait for are withdrawn.
3. **At send time** (`notify.dispatch_pending`). Every queued `ALERT_NEW`, including retries, is checked again. If the donor is now in a waiting period, has opted out, the alert was withdrawn or the request closed, nothing is sent. The row is marked `suppressed` and hidden from the inbox.
4. **Direct link.** Pledging from a shared link is refused with `CONTRIB_DONOR_IN_COOLDOWN` and the date. The request page explains it: "You can't donate this yet. You'll be eligible on 27 February 2027."

Fatigue limits, quiet hours and preferences still apply on top.

## Donor screens

* **Dashboard → When can I donate?** One line per type: "You can donate now", or "Next: 27 Feb 2027 (90 days left)". It explains that no requests are sent during the wait, has switches for which types the donor gives, and an opt-in "Remind me once when I can donate again".
* **My donations** (`/donor/donations`): history with status, and "add a past donation" (type and date). These count for waiting periods only.
* **Reminder.** The scheduler sends `COOLDOWN_ENDED` once per waiting-period end and type (`reminded_for` remembers the date). Tested: three runs, one message.
