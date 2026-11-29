# Locations and profiles

## What the location directory holds

| Level | Rows | Official (BBS) | Completeness |
| --- | --- | --- | --- |
| Division | 8 | 8 | complete |
| District | 64 | 64 | complete |
| Upazila | 495 | 495 | complete for the 2025 BBS list |
| City corporation | 12 | 12 | complete for the 2025 BBS list |
| Union | 4,537 | 4,390 | nearly complete; 147 have no BBS code ("compiled") |
| Municipality (Pourashava) | 339 | 306 | names from a compiled list; "official" = matched to a BBS pourashava |
| Thana (metropolitan) | 56 | 56 | BBS 2011: newer metropolitan thanas are missing |
| Ward | 157 | 157 | BBS 2011: Barishal, Chattogram, Khulna, Rajshahi and Sylhet only (Sylhet has newer wards) |
| Village | 4,098 | 0 | OpenStreetMap. **Bangladesh has roughly 87,000 villages, so most are missing** |
| Area / neighbourhood | 1,332 | 0 | OpenStreetMap, partial |
| Post office / postcode | 1,349 | 0 | GeoNames; search only |

**Left out on purpose.** Dhaka's wards: the open BBS file still has the numbering from before the city was split, so
it would be wrong today. Another package was rejected because its ward counts did not match reality. Wards of unions and
municipalities have no open source. Nothing was invented to fill gaps: people can type a missing place.

## Hierarchy

There is no forced chain. `roktoloop_core/locations.py` lists what can contain what; every row stores its ancestors.
The form asks the server which levels exist under the chosen place and shows only those. A home has an upazila **or** a
city corporation, and a union **or** a municipality. The server re-checks every combination (`validate_slots`).

## Typed-in places

"Can't find your location?" saves a private `custom_locations` row. It is labelled unverified and is not in the official
list or in search. An admin can approve it (becomes a place with status *approved*), link it to an existing place, or reject it.

## Updating the data

```bash
cd backend
python scripts/build_locations.py --src <downloads>      # CSV files, see the script for the layout
python scripts/import_locations.py --dry-run
python scripts/import_locations.py --polygons bgd_admin3.geojson --osm-hospitals ../logs/osm/facilities.json
```

Repeatable: rows match by stable id (BBS code where there is one), admin-edited rows are kept, nothing is deleted.
The second form also places every hospital in the official upazila or city polygon that contains it.

Downloads: [HDX COD-AB Bangladesh](https://data.humdata.org/dataset/cod-ab-bgd) ·
[nuhil/bangladesh-geocode](https://github.com/nuhil/bangladesh-geocode) ·
[iqbalhasandev/bangladesh-geo-json](https://github.com/iqbalhasandev/bangladesh-geo-json) · Overpass API.

## Bulk import (Admin → Places)

CSV or JSON, at most 2,000 rows. *Check* validates every row and writes nothing. One invalid row stops the import;
duplicates are skipped and listed. Each import is one transaction, needs a stated source, and can be undone: rows it
added are hidden, except rows already in use.

## Profile and privacy

* The profile is readable only by its owner. Phone, email, full name, birth date, gender and address are never public.
* Photo, district and bio appear on the public donor page only if the owner switches them on, and only to signed-in users.
* Photos are cropped and re-encoded in the browser, which removes GPS data. The server refuses anything that still has
  camera metadata, anything over 200 KB, and anything that is not JPEG, PNG or WebP.
* A donor without a map pin is placed at the reference point of the chosen area, snapped to the 500 m grid. A pin the
  donor placed is moved only if they ask.
* **Find donors by area** returns counts only and never shows a number below 5. Other places are counted only if the
  user widens the search. Donors who have not set an address are not counted. QDPA alerting still uses distance.
