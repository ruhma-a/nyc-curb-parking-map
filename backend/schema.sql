-- Rebuilt from scratch by load.py on every load.
CREATE EXTENSION IF NOT EXISTS postgis;

DROP TABLE IF EXISTS zone_signs, sign_rules, signs, zones CASCADE;

-- One stretch of curb. Geometry is in NY State Plane feet (EPSG:2263), so distances are planar and fast.
CREATE TABLE zones (
    id          integer PRIMARY KEY,
    segment_id  text NOT NULL,
    borough     text NOT NULL,
    on_street   text NOT NULL,
    from_street text,
    to_street   text,
    side        text,
    geom        geometry(LineString, 2263) NOT NULL
);

CREATE TABLE signs (
    id   integer PRIMARY KEY,
    text text NOT NULL UNIQUE
);

-- The rules rules.js found on each sign. `week` holds the minutes of the week the rule is on, with
-- Monday 00:00 = 0. That makes "is it on now?" and "does it start during my stay?" one overlap test.
CREATE TABLE sign_rules (
    sign_id      integer  NOT NULL REFERENCES signs,
    position     smallint NOT NULL,
    status       text     NOT NULL CHECK (status IN ('restricted', 'unknown', 'metered', 'open')),
    label        text     NOT NULL,
    week         int4multirange NOT NULL,
    season_start smallint,               -- month * 100 + day, inclusive; NULL = all year
    season_end   smallint,
    PRIMARY KEY (sign_id, position)
);

CREATE TABLE zone_signs (
    zone_id  integer  NOT NULL REFERENCES zones,
    position smallint NOT NULL,
    sign_id  integer  NOT NULL REFERENCES signs,
    PRIMARY KEY (zone_id, position)
);

-- The minutes of the week from `start` for `length` minutes, wrapping from Sunday night to Monday
CREATE OR REPLACE FUNCTION week_span(start integer, length integer) RETURNS int4multirange
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN start + length <= 10080
        THEN int4multirange(int4range(start, start + length))
        ELSE int4multirange(int4range(start, 10080), int4range(0, start + length - 10080))
    END
$$;

CREATE OR REPLACE FUNCTION in_season(season_start smallint, season_end smallint, month_day integer) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
    SELECT season_start IS NULL
        OR CASE WHEN season_start <= season_end
            THEN month_day BETWEEN season_start AND season_end
            ELSE month_day >= season_start OR month_day <= season_end
        END
$$;

CREATE OR REPLACE FUNCTION month_day(day date) RETURNS integer
LANGUAGE sql IMMUTABLE AS $$
    SELECT extract(month FROM day)::int * 100 + extract(day FROM day)::int
$$;

-- What a zone's signs say about parking for `stay` minutes (at most a day) from `minute` of the week. The strictest
-- rule wins, as in evaluate() in rules.js. The part of a stay after midnight is checked against the next day's
-- season: at 11 PM on May 14, a two-hour stay runs into a rule for "MAY 15-SEP 15".
DROP FUNCTION IF EXISTS zone_status(integer, int4multirange, integer);   -- an earlier version
CREATE OR REPLACE FUNCTION zone_status(zone integer, minute integer, stay integer, arrival date)
RETURNS TABLE (status text, label text)
LANGUAGE sql STABLE AS $$
    SELECT coalesce(strictest.status, CASE WHEN has_rules THEN 'open' ELSE 'unknown' END),
           coalesce(strictest.label, CASE WHEN has_rules THEN 'Open parking' ELSE 'No parking rule on file' END)
    FROM (SELECT EXISTS (SELECT FROM zone_signs JOIN sign_rules USING (sign_id) WHERE zone_id = zone) AS has_rules,
                 least(stay, 1440 - minute % 1440) AS before_midnight) r
    LEFT JOIN LATERAL (
        SELECT sr.status, sr.label
        FROM zone_signs zs JOIN sign_rules sr USING (sign_id)
        WHERE zs.zone_id = zone
          AND (sr.week && week_span(minute, before_midnight)
                   AND in_season(sr.season_start, sr.season_end, month_day(arrival))
               OR sr.week && week_span((minute + before_midnight) % 10080, stay - before_midnight)
                   AND in_season(sr.season_start, sr.season_end, month_day(arrival + 1)))
        ORDER BY array_position(ARRAY['restricted', 'unknown', 'metered', 'open'], sr.status), zs.position, sr.position
        LIMIT 1
    ) strictest ON true
$$;

-- Minutes from `minute` until a restriction next starts, or NULL if none does in the coming week.
-- Each rule is checked against the season on the day it would start, not on the day of arrival: on May 14,
-- a rule for "MAY 15-SEP 15" starts tomorrow. A day is cut off at midnight so the season can begin there.
DROP FUNCTION IF EXISTS minutes_until_restricted(integer, integer, integer);   -- an earlier version
CREATE OR REPLACE FUNCTION minutes_until_restricted(zone integer, minute integer, arrival date) RETURNS integer
LANGUAGE sql STABLE AS $$
    SELECT min(ahead * 1440 + lower(during) % 1440 - minute % 1440)
    FROM zone_signs zs
    JOIN sign_rules sr USING (sign_id)
    CROSS JOIN generate_series(0, 7) AS ahead
    CROSS JOIN LATERAL (SELECT (minute / 1440 + ahead) % 7 * 1440 AS midnight) today
    CROSS JOIN LATERAL unnest(sr.week * int4multirange(int4range(midnight, midnight + 1440))) AS during
    WHERE zs.zone_id = zone
      AND sr.status = 'restricted'
      AND ahead * 1440 + lower(during) % 1440 >= minute % 1440
      AND in_season(sr.season_start, sr.season_end, month_day(arrival + ahead))
$$;
