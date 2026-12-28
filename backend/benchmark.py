"""Time the nearby-parking query with and without the GiST index:  python backend/benchmark.py

The index is dropped inside a transaction that is rolled back, so the database is left as it was. Both runs use the
same random places and times, with the data already in memory, and must return the same rows.
"""
import argparse
import os
import random
import statistics
import time
from datetime import datetime, timedelta

import psycopg

from db import DATABASE_URL
from queries import NEARBY, nearby_params

SPATIAL_ONLY = """
SELECT count(*) FROM zones
WHERE ST_DWithin(geom, ST_Transform(ST_SetSRID(ST_MakePoint(%(lng)s, %(lat)s), 4326), 2263),
                 %(radius_m)s * %(feet_per_meter)s)
"""


def run(conn, sql, cases):
    times, results = [], []
    for params in cases:
        started = time.perf_counter()
        results.append(conn.execute(sql, params).fetchall())
        times.append((time.perf_counter() - started) * 1000)
    return times, results


def percentile(times, p):
    return statistics.quantiles(times, n=100, method="inclusive")[p - 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--queries", type=int, default=50)
    parser.add_argument("--radius", type=float, default=250, help="meters")
    args = parser.parse_args()

    pick = random.Random(42)
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        zone_ids = pick.sample(range(1, conn.execute("SELECT count(*) FROM zones").fetchone()[0] + 1), args.queries)
        places = conn.execute("""
            SELECT ST_Y(p), ST_X(p) FROM unnest(%s::int[]) WITH ORDINALITY AS chosen(id, n) JOIN zones USING (id),
            LATERAL (SELECT ST_Transform(ST_LineInterpolatePoint(geom, 0.5), 4326) AS p) center ORDER BY n
        """, (zone_ids,)).fetchall()
        cases = [nearby_params(lat, lng, datetime(2026, 1, 5) + timedelta(minutes=pick.randrange(364 * 1440)),
                               args.radius, 0, ["open", "metered"], 25) for lat, lng in places]

        version, workers, buffers = conn.execute(
            "SELECT version(), current_setting('max_parallel_workers_per_gather'), current_setting('shared_buffers')"
        ).fetchone()
        print(f"{version.split(' (')[0]}, {os.cpu_count()} CPUs, shared_buffers {buffers}, "
              f"up to {workers} parallel workers per query")
        size = conn.execute("SELECT pg_size_pretty(pg_relation_size('zones_geom_gist'))").fetchone()[0]
        print(f"{args.queries} random curbs, {args.radius:.0f} m radius, index size {size}\n")

        print(f"{'':28}{'median':>10}{'p95':>10}")
        for name, sql in [("Spatial lookup only", SPATIAL_ONLY), ("Full API query", NEARBY)]:
            run(conn, sql, cases)   # warm up
            with_index, expected = run(conn, sql, cases)
            with conn.transaction(force_rollback=True):
                conn.execute("DROP INDEX zones_geom_gist")
                run(conn, sql, cases[:5])
                without_index, actual = run(conn, sql, cases)
            assert actual == expected, "the index changed the results"

            print(name)
            for label, times in [("without GiST index", without_index), ("with GiST index", with_index)]:
                print(f"  {label:26}{percentile(times, 50):7.2f} ms{percentile(times, 95):7.2f} ms")
            print(f"  {'speedup (median)':26}{percentile(without_index, 50) / percentile(with_index, 50):7.0f} x\n")


if __name__ == "__main__":
    main()
