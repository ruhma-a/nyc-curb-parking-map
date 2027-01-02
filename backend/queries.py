"""The one query behind the API, kept apart so benchmark.py times exactly what the API runs."""

FEET_PER_METER = 3937 / 1200  # US survey feet, the unit of EPSG:2263

NEARBY = """
WITH here AS (
    SELECT ST_Transform(ST_SetSRID(ST_MakePoint(%(lng)s, %(lat)s), 4326), 2263) AS point
)
SELECT z.id, z.borough, z.on_street, z.from_street, z.to_street, z.side,
       s.status, s.label,
       round((ST_Distance(z.geom, here.point) / %(feet_per_meter)s)::numeric, 1)::float AS distance_m,
       round((ST_Length(z.geom) / %(feet_per_meter)s)::numeric, 1)::float AS length_m,
       CASE WHEN s.status IN ('open', 'metered')
            THEN minutes_until_restricted(z.id, %(minute)s, %(arrival)s) END AS minutes_left,
       ARRAY(SELECT text FROM zone_signs zs JOIN signs ON signs.id = zs.sign_id
             WHERE zs.zone_id = z.id ORDER BY zs.position) AS signs,
       ST_AsGeoJSON(ST_Transform(z.geom, 4326), 6)::json AS geometry
FROM here
JOIN zones z ON ST_DWithin(z.geom, here.point, %(radius_m)s * %(feet_per_meter)s)
CROSS JOIN LATERAL zone_status(z.id, week_span(%(minute)s, %(stay)s), %(month_day)s) s
WHERE s.status = ANY(%(statuses)s)
ORDER BY ST_Distance(z.geom, here.point), z.id
LIMIT %(limit)s
"""


def nearby_params(lat, lng, at, radius_m, stay_minutes, statuses, limit):
    return {
        "lat": lat, "lng": lng, "radius_m": radius_m, "limit": limit, "statuses": statuses,
        "minute": at.weekday() * 1440 + at.hour * 60 + at.minute,
        "month_day": at.month * 100 + at.day,
        "arrival": at.date(),
        "stay": max(stay_minutes, 1),
        "feet_per_meter": FEET_PER_METER,
    }
