"""Load the borough zone files into PostGIS, replacing what is there:

    python backend/load.py

Sign rules come from sign_rules.json, written by export_rules.js.
"""
import json
import time
from pathlib import Path

import psycopg

from db import DATABASE_URL

HERE = Path(__file__).parent
ZONES_DIR = HERE.parent / "zones"


def read_zones():
    for path in sorted(ZONES_DIR.glob("zones_*.geojson")):
        borough = path.stem.removeprefix("zones_")
        for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
            yield borough, feature


def tidy(name):
    return " ".join(name.split()) if name else None


def main():
    started = time.perf_counter()
    rules = json.loads((HERE / "sign_rules.json").read_text(encoding="utf-8"))
    sign_ids = {sign: i for i, sign in enumerate(rules, start=1)}

    # One transaction: if anything fails, the previous data is still there
    with psycopg.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        cur.execute((HERE / "schema.sql").read_text())

        with cur.copy("COPY signs (id, text) FROM STDIN") as copy:
            for sign, sign_id in sign_ids.items():
                copy.write_row((sign_id, sign))

        with cur.copy(
            "COPY sign_rules (sign_id, position, status, label, week, season_start, season_end) FROM STDIN"
        ) as copy:
            for sign, sign_rules in rules.items():
                for position, rule in enumerate(sign_rules):
                    week = "{" + ",".join(f"[{start},{end})" for start, end in rule["week"]) + "}"
                    season = rule["season"] or (None, None)
                    copy.write_row((sign_ids[sign], position, rule["status"], rule["label"], week, *season))

        cur.execute("CREATE TEMP TABLE raw (LIKE zones, lonlat geometry(LineString, 4326)) ON COMMIT DROP")
        cur.execute("ALTER TABLE raw ALTER geom DROP NOT NULL")
        zone_signs = []
        with cur.copy(
            "COPY raw (id, segment_id, borough, on_street, from_street, to_street, side, lonlat) FROM STDIN"
        ) as copy:
            for zone_id, (borough, feature) in enumerate(read_zones(), start=1):
                p = feature["properties"]
                points = ",".join(f"{lng} {lat}" for lng, lat in feature["geometry"]["coordinates"])
                copy.write_row((
                    zone_id, p["SegmentID"], borough, tidy(p["on_street"]), tidy(p["from_street"]),
                    tidy(p["to_street"]), p["side_of_street"], f"SRID=4326;LINESTRING({points})",
                ))
                signs = [s for s in (p["regulations"] or "").split(" | ") if s]
                zone_signs += [(zone_id, position, sign_ids[sign]) for position, sign in enumerate(signs)]
        cur.execute("""
            INSERT INTO zones
            SELECT id, segment_id, borough, on_street, from_street, to_street, side, ST_Transform(lonlat, 2263)
            FROM raw
        """)
        zone_count = cur.rowcount

        with cur.copy("COPY zone_signs (zone_id, position, sign_id) FROM STDIN") as copy:
            for row in zone_signs:
                copy.write_row(row)

        cur.execute((HERE / "indexes.sql").read_text())

    print(f"Loaded {zone_count:,} zones and {len(zone_signs):,} signs in {time.perf_counter() - started:.0f} s")


if __name__ == "__main__":
    main()
