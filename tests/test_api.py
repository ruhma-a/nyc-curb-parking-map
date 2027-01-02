"""Run with:  pytest tests/   (needs the database that backend/load.py fills, and Node)"""
import json
import random
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app import app  # noqa: E402
from db import DATABASE_URL  # noqa: E402

UPPER_EAST_SIDE = {"lat": 40.7780, "lng": -73.9540}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def nearby(client, **params):
    response = client.get("/parking/nearby", params={**UPPER_EAST_SIDE, "at": "2026-07-14T15:00", **params})
    assert response.status_code == 200, response.text
    return response.json()


def test_every_zone_is_loaded(client):
    assert client.get("/health").json() == {"zones": 156_314}


def test_nearby_is_sorted_parkable_and_in_range(client):
    features = nearby(client, limit=50)["features"]
    assert len(features) == 50
    distances = [f["properties"]["distance_m"] for f in features]
    assert distances == sorted(distances) and distances[-1] <= 250
    assert {f["properties"]["status"] for f in features} <= {"open", "metered"}


def test_a_longer_stay_only_removes_curb(client):
    ids = [{f["id"] for f in nearby(client, at="2026-07-14T07:00", stay_minutes=m, limit=500)["features"]}
           for m in (0, 120, 600)]
    assert ids[0] > ids[1] > ids[2]


def test_a_stay_ends_before_the_next_restriction(client):
    for f in nearby(client, at="2026-07-14T07:00", stay_minutes=120, limit=500)["features"]:
        until = f["properties"]["parkable_until"]
        assert until is None or datetime.fromisoformat(until) >= datetime.fromisoformat("2026-07-14T09:00-04:00")


def ask_about(signs, question, *values):
    """The answer to a question about zone -1, a made-up zone with these signs. Nothing is saved."""
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("INSERT INTO zones SELECT -1, '', '', '', '', '', '', geom FROM zones LIMIT 1")
        conn.execute("INSERT INTO zone_signs SELECT -1, row_number() OVER (), id FROM signs WHERE text = ANY(%s)", (signs,))
        found = conn.execute(question, values).fetchone()[0]
        conn.rollback()
    return found


SUMMER_WEEKENDS = "NO PARKING MAY 15-SEP 15 SATURDAY SUNDAY & HOLIDAYS"
FRIDAY_3PM, SUNDAY_3PM = 4 * 1440 + 900, 6 * 1440 + 900


@pytest.mark.parametrize("signs, minute, arrival, expected", [
    ([SUMMER_WEEKENDS], FRIDAY_3PM, "2027-05-14", 540),      # the season starts tomorrow
    ([SUMMER_WEEKENDS], FRIDAY_3PM, "2027-07-16", 540),
    ([SUMMER_WEEKENDS], FRIDAY_3PM, "2026-09-18", None),     # the season is over
    (["NO PARKING (SANITATION BROOM SYMBOL) MONDAY 11:30AM-1PM"], SUNDAY_3PM, "2026-07-12", 1230),   # into the next week
    (["2 HMP 9AM-7PM EXCEPT SUNDAY"], FRIDAY_3PM, "2026-07-17", None),   # a meter is not a restriction
])
def test_time_left_until_the_next_restriction(signs, minute, arrival, expected):
    assert ask_about(signs, "SELECT minutes_until_restricted(-1, %s, %s::date)", minute, arrival) == expected


SUMMER = "NO PARKING ANYTIME MAY 15 - SEPT 30"
MONDAY_NIGHT = "NO PARKING (SANITATION BROOM SYMBOL) MOON & STARS (SYMBOLS) MONDAY MIDNIGHT-3AM"
FRIDAY_11PM, SUNDAY_11PM = 4 * 1440 + 1380, 6 * 1440 + 1380


@pytest.mark.parametrize("sign, minute, stay, arrival, expected", [
    (SUMMER, FRIDAY_11PM, 60, "2027-05-14", "open"),          # gone by midnight, when the season starts
    (SUMMER, FRIDAY_11PM, 120, "2027-05-14", "restricted"),   # still there when it starts
    (SUMMER, FRIDAY_11PM, 120, "2027-05-07", "open"),
    (SUMMER, 3 * 1440 + 1380, 120, "2027-09-30", "restricted"),   # its last hour
    (MONDAY_NIGHT, SUNDAY_11PM, 60, "2027-05-16", "open"),
    (MONDAY_NIGHT, SUNDAY_11PM, 120, "2027-05-16", "restricted"),   # into the next week
])
def test_a_stay_past_midnight_uses_the_next_days_season(sign, minute, stay, arrival, expected):
    assert ask_about([sign], "SELECT status FROM zone_status(-1, %s, %s, %s::date)", minute, stay, arrival) == expected


def test_the_api_serves_the_map_but_not_its_own_source(client):
    for path in ("/", "/rules.js", "/search.js", "/nearby.js", "/zones/borough_grid.json"):
        assert client.get(path).status_code == 200, path
    for path in ("/backend/db.py", "/.git/config", "/zones/../backend/db.py", "/app.js"):
        assert client.get(path).status_code in (404, 422), path


def test_times_with_an_offset_are_converted_to_new_york(client):
    assert nearby(client, at="2026-07-14T19:00Z") == nearby(client, at="2026-07-14T15:00")


def test_bad_input_is_rejected(client):
    for bad in ({"lat": 51.5}, {"radius_m": 5000}, {"at": "3pm"}, {"limit": 0}):
        assert client.get("/parking/nearby", params={**UPPER_EAST_SIDE, **bad}).status_code == 422


def test_database_and_map_agree():
    """SQL and rules.js evaluate the same rules separately. Check them on every combination of signs in the city."""
    pick = random.Random(1)
    moments = [{"day": d, "minutes": pick.randrange(1440), "monthDay": pick.choice([115, 515, 516, 715, 930, 1001, 1231])}
               for d in range(7) for _ in range(3)]
    with psycopg.connect(DATABASE_URL) as conn:
        rows = conn.execute("""
            SELECT min(zone_id), curb FROM (
                SELECT zone_id, string_agg(text, ' | ' ORDER BY position) AS curb
                FROM zone_signs JOIN signs ON signs.id = sign_id GROUP BY zone_id
            ) curbs GROUP BY curb ORDER BY 1
        """).fetchall()
        zones, curbs = zip(*rows)
        assert len(curbs) > 11_000

        output = subprocess.run(["node", ROOT / "tests" / "expected_statuses.js"], check=True, capture_output=True,
                                text=True, input=json.dumps({"curbs": curbs, "moments": moments})).stdout
        expected = json.loads(output)
        for i, at in enumerate(moments):
            actual = conn.execute(
                "SELECT status, label FROM unnest(%s::int[]) WITH ORDINALITY AS z(id, n), "
                "zone_status(z.id, %s, 1, %s::date) ORDER BY n",
                (list(zones), at["day"] * 1440 + at["minutes"], f"2028-{at['monthDay'] // 100}-{at['monthDay'] % 100}")).fetchall()
            differences = [(curb, a, e[i]) for curb, a, e in zip(curbs, actual, expected) if list(a) != e[i]]
            assert not differences, (at, len(differences), differences[:3])
