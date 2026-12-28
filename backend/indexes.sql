-- Built after the data is loaded, which is faster than updating them row by row.
CREATE INDEX zones_geom_gist ON zones USING gist (geom);
ANALYZE zones, signs, sign_rules, zone_signs;
