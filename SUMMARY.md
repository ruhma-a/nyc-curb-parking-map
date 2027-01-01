# Curb-line mapping: summary

`map_curb_lines.py` attaches NYC DOT parking regulations to LION street geometry and writes `continuous_parking_zones.geojson`.

## Inputs
- **Parking Regulation Locations and Signs** CSV (OpenData). Only signs with `sign_x_coord`/`sign_y_coord` are used. These are NYC State Plane feet (EPSG:2263), not lat/lon.
- **LION** (`lion.gdb`, layer `lion`, same CRS). Street-type segments only (`FeatureTyp == '0'`).

## How continuous zones are built
1. **Match:** each sign is matched to the nearest LION segment with the same street name and borough (within 100 ft).
2. **Curb:** the segment centerline is offset half of `StreetWidth_Min` toward the sign's `side_of_street`.
3. **Position:** each sign is projected onto the segment to get its distance along the block, so signs are ordered by position and not by CSV row.
4. **Extent:** a rule runs from its sign to the next post carrying the same rule, past any other signs in between. Without one it stops at the next post, or the end of the segment. A one-way arrow (`arrow_direction`) limits it to one direction. A two-way arrow, or none, covers both.
5. **Cut:** the curb is cut where the rules change. Each piece lists all the regulations covering it and gets a `rule_class` (the strictest rule wins).

## Output
Each zone has `SegmentID`, `on_street`, `from_street`, `to_street`, `borough`, `side_of_street`, `start_ft`, `end_ft`, `rule_class`, `regulations` and `order_numbers`. The file is in EPSG:4326. Records that fail a check, and signs that can't be placed go to `rejected_signs.csv` with a reason.

## Run
```
python map_curb_lines.py --signs <parking csv> --lion <lion.gdb>
```

## Latest run (signs of 2027-01-01, LION 26c)
- 441,573 records read, of which 404,353 have coordinates. Of those, 337,459 are parking signs; the rest are locator numbers and sign panels.
- 328,301 parking signs (97.3%) were placed, on 101,165 curbs in 156,314 zones. 9,158 were rejected:
  4,946 for a street name that is not in LION, 3,224 for lying over 100 ft from the street they name, and 988 for a side that does not fit the street's direction.
- It takes about a minute. The first version took 6 minutes and produced 308,929 zones from the same input, half of them neighbours with identical rules.
- Letting a rule run to its closing sign changed the rules on 3.4% of curbs and 1.4% of curb length. Street names spelled another way ("THIRD AVENUE", "6 AVENUE") rescued 889 signs.

## Map data
The full output is 80 MB, too big for GitHub or a browser, so `split_boroughs.py` writes one slim file per borough to `zones/` (58 MB in total, largest file 22 MB). `index.html` loads one borough at a time, starting with Manhattan, and colors each zone by `rule_class`.
```
python split_boroughs.py --zones continuous_parking_zones.geojson
```
Run `map_curb_lines.py` first, and rerun both when the signs CSV or LION is updated. Built from LION 26c and the signs of 2027-01-01.
