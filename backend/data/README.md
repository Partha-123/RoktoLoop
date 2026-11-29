# Bangladesh location data

| File | Rows | Licence |
| --- | --- | --- |
| `locations.csv` | 7,017 | Mixed open sources, attribution required (below) |
| `locations_osm.csv` | 5,430 | **ODbL 1.0**, © OpenStreetMap contributors |

Sources: Bangladesh Bureau of Statistics via UN OCHA COD-AB (CC BY 3.0 IGO); nuhil/bangladesh-geocode (MIT);
iqbalhasandev/bangladesh-geo-json (MIT); GeoNames postal codes (CC BY 4.0). Built by `scripts/build_locations.py`;
every row names its source. Changes made: normalised, joined, de-duplicated, some spellings replaced (the original
spelling is kept as an alias). The MIT licence of this repository does not cover these two files. See `docs/LOCATIONS.md`.
