# Nationwide hospital directory

RoktoLoop uses one hospital table everywhere: the request form, hospital pages, the map, QDPA's hospital-centred matching, recurring plans, badges and the admin tools.

The live site holds **2,923** facilities: a single-pass import merges 152 duplicates. The local figures below come from a database first filled by an older importer.

## What is in it (local import, 29 Nov 2026)

| | Count |
| --- | --- |
| Health facilities fetched from OpenStreetMap (all of Bangladesh) | 3,214 |
| Skipped: no name in OSM | 139 |
| Merged as duplicates (fuzzy name + distance) | 118 |
| **Listed in the directory** | **2,957** |
| Districts with at least one facility | 64 of 64 |
| Upazilas with at least one facility | 394 |
| Without a Bangla name | 2,767 (94%) |
| Without a district | 0 |

By type: hospital (ownership unknown) 1,435 · clinic 819 · diagnostic centre 337 · upazila health complex 246 · specialized 64 · district hospital 22 · private hospital 18 · blood bank 13 · government medical college hospital 3.

By division: Dhaka 1,182 · Chattogram 403 · Khulna 328 · Rajshahi 324 · Rangpur 296 · Mymensingh 202 · Barishal 118 · Sylhet 104.

The full per-district table is written by the importer to `logs/hospital-coverage-<date>.md`.

**Honesty rules.**
* The UI never says "all hospitals". It shows the real count and the sentence "This is not every facility in Bangladesh; add yours if it's missing."
* Government ownership is only claimed when OSM tags say so (`operator:type=government`). This is why only 3 rows are typed "government medical college hospital": most government hospitals in OSM have no ownership tag, so they stay "hospital". Admins can correct the type.
* Nothing is invented. Names, coordinates and phone numbers come from OSM or from a person who suggested the hospital. A community suggestion without a map pin is placed at the average position of that district's hospitals and marked **approximate location** until an admin fixes it.

## Structured location, categories and ownership (d52f8c1ab7e4)

Every facility is placed in the official division, district and upazila or city corporation polygon that contains its
coordinates; nothing is guessed from the name. Categories are split into hospitals and other healthcare facilities.
Specialized, general and community types come from words in the facility's own name. Ownership, emergency service,
opening hours and postcode are stored only when OpenStreetMap states them (few rows do); otherwise they stay empty and the
page says "Unknown". Upazila health complexes are government by definition. No facility has been checked by RoktoLoop yet.

## Sources and licences

| Source | Used? | Licence | Attribution |
| --- | --- | --- | --- |
| OpenStreetMap via the Overpass API | yes | Open Database Licence 1.0 (ODbL) | "© OpenStreetMap contributors", shown under the map and in the directory. Every imported row stores `licence = "ODbL-1.0 (© OpenStreetMap contributors)"` |
| Community suggestions ("My hospital is not listed") | yes | provided by RoktoLoop users | reviewed by admins |
| DGHS Facility Registry (Shared Health Record) | **no** | No public licence for reuse was found on 29 Nov 2026 | Could be added if DGHS grants permission |
| Websites of hospitals, Wikipedia lists, maps apps | **no** | terms restrict copying, or the data is thin | — |

ODbL obligations for a public deployment: keep the attribution visible, and if the hospital table is redistributed as a database it must stay under ODbL ("share-alike"). Showing hospitals inside the app is fine.

## Import pipeline

```bash
cd backend
python scripts/import_hospitals_osm.py --cache ../logs/osm   # download once, reuse the raw JSON
python scripts/import_hospitals_osm.py --dry-run              # report only
```

1. **Facilities.** One Overpass query for every `amenity=hospital|clinic` and `healthcare=hospital|clinic|blood_donation|laboratory|centre` inside Bangladesh, with centre points for buildings.
2. **Areas.** A second query maps each facility to its OSM administrative boundaries: division (admin level 4), district (5), upazila (6). It covers 8 divisions, 64 districts and 476 upazila boundaries. Spellings are normalised (Chittagong→Chattogram, Comilla→Cumilla, Jessore→Jashore, Bogra→Bogura, "Bandarban Hill"→Bandarban).
3. **Classification** (`roktoloop_core/hospitals.py: classify`) from OSM tags and the name.
4. **De-duplication.** Two places are the same when the names are very similar (similarity ≥ 0.88, also comparing the Bangla/English sound-alike key) and they are within 300 m. An identical normalised name within 1 km also counts. The other spelling becomes an alias.
5. **Repeatable.** Rows are matched by OSM id and refreshed. Admin-verified names and positions are never overwritten, nor is any value an admin changed with Edit (taken from the audit log). Admin or community rows only get empty fields filled. Nothing is deleted; places missing from a later extract are counted in the report.

A second run on the same data added 0 rows (checked).

## Search

* **Typeahead** with a 250 ms debounce and pages of 12 results (`paged=true` gives `{items, has_more}`, "Show more" loads the next page).
* **Bangla and English spellings.** Each hospital stores a `search_key` with its lower-cased names plus a consonant skeleton shared by both scripts, so "ঢাকা মেডি", "dhaka med" and "DHAKA MEDICAL" find the same hospital. Names starting with the query come first, then shorter names.
* **Filters** by division, district, upazila and type (`GET /api/hospitals/areas` lists the areas with counts).
* **Near me** (`near_lat`, `near_lon`) uses the browser's location only after the user allows it, then widens 5 → 15 → 40 → 120 km until there are enough results.
* **Recently used.** The last 5 picked hospitals are kept in the browser (`localStorage`), never on the server.

Indexes: `(lat, lon)`, `district`, `(division, district, upazila)`, `(is_active, verification)`, `name_en`.

**PostGIS was not used.** It isn't installed locally. A bounding box on indexed lat/lon plus exact distance is fast at this size (about 3,000 rows). Supabase offers PostGIS for free if it is ever needed.

## Missing-hospital flow

1. On the request form (or anywhere the picker appears): **My hospital is not listed** → name, optional Bangla name, district, optional "use my current location".
2. The hospital is created as `verification = suggested` and can be used on a request straight away. It is shown with an **Unverified** badge. Admins get a notification. Limit: 5 suggestions per user per day.
3. **Admin → Hospitals** shows the queue with possible duplicates nearby:
   * **Approve**: becomes verified, and the person who suggested it is told.
   * **Reject**: hidden, and the person is told.
   * **Merge**: requests, plans, hospital staff and donation records move to the target. Badges are recalculated, the old row is kept as `merged`, and the old name becomes an alias.
   * **Deactivate**.
4. Every action is in the audit log.

## Admin tools

* Coverage numbers.
* The verification queue and a list of all hospitals by state.
* **Edit** (on each hospital in Admin → Hospitals): names, type, areas, contact, position, aliases, and a logo only with a permission record (see [BADGES.md](BADGES.md)).
* Approve, reject, merge, deactivate.
* Refreshing the data from OSM is a command (above), not a web button, because the download takes minutes and should run from a laptop or a one-off job.

## Hospital staff (added 5 Dec 2026)

A member who works at a hospital opens **Menu → Hospital staff** (`/staff`), picks the hospital, or adds it with
"My hospital is not listed", writes their job, and sends a request. Asking changes nothing: they stay a member.
An admin sees the request at the top of **Admin → Users** and approves or rejects it (with an optional reason the
person sees). Approval makes them `hospital_staff` for that hospital; both decisions are notified and audited.

Staff can, for requests at their own hospital only: see the list on `/staff`, mark a request verified, see pledges
with donor contact, confirm or reject pledges, and mark a donation as given (a verified donation record). They have
no admin access and cannot edit hospitals, other users or site content. Admins and volunteers can't apply (they
would lose their own role). Table: `staff_requests` (migration `e3a1f0c2b7d9`, additive, RLS on).

**ID card (added 5 Dec 2026).** A request to join must include a photo of the staff ID card. The app shrinks it to
1600 px and re-encodes it as JPEG in the browser (removing camera data such as GPS); the server accepts JPEG, PNG or
WebP up to 700 KB and refuses pictures that still carry metadata. Only the person who sent it and admins can open it
(`GET /api/staff/requests/{id}/id-card`, never cached); anyone else gets "not found", and every admin view is written
to the audit log. A join request without an ID card can't be approved.

**Signing up as staff or a doctor (added 6 Dec 2026).** The sign-up form has "I am hospital staff or a doctor".
Ticked, it needs the hospital (from the list, or typed in with "My hospital is not listed", which is added as
unverified), the profession and the ID card photo; without the photo no account is created
(`POST /api/auth/register` with `staff`). The person lands on the staff page with a waiting request.

**Removing an ID card.** Users can't delete or replace their ID card. They ask an admin, with a reason
(`POST /api/staff/id-card/removal`); only the admin's approval deletes the picture (audited as `id_card_removed`;
the staff role is not changed). Someone with no card (removed, or staff given the role directly) can add one again
(`POST /api/staff/id-card`), once. Migration `a1c9e5f3d207` (CHECK constraint only).

**Profession.** Every profile shows a profession, set only by admins: when they approve a join request (its job title
becomes the profession), when they approve a "profession change" request the user sends from their profile, or by
editing the profile in Admin → Users (audited, field name only). The user's own profile form can't change it.
Migration `f7b2c4d81e05` (additive; copies the job title of already approved staff).
