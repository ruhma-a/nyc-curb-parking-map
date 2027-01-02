import argparse
import re
from itertools import groupby
from operator import itemgetter

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import LineString
from shapely.ops import linemerge, substring
from shapely.strtree import STRtree

NYC_STATE_PLANE = "EPSG:2263"
BOROUGH_CODES = {"Manhattan": 1, "Bronx": 2, "Brooklyn": 3, "Queens": 4, "Staten Island": 5}
SIDE_VECTORS = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}
COMPASS_VECTORS = {"North": (0, 1), "South": (0, -1), "East": (1, 0), "West": (-1, 0)}

MAX_MATCH_DISTANCE_FT = 100
DEFAULT_STREET_WIDTH_FT = 30
MIN_ZONE_LENGTH_FT = 1

# What build_zones needs to know about each sign
SIGN_COLUMNS = [
    "lion_idx", "side_of_street", "StreetWidth_Min", "SegmentID", "sign_x_coord", "sign_y_coord",
    "arrow", "arrow_direction", "regulation", "order_number", "sign_description",
    "borough", "on_street", "from_street", "to_street",
]

# Strictest first; the first pattern found in a description sets the zone's rule class
RULE_CLASSES = [
    ("no_stopping", r"NO STOPPING"),
    ("no_standing", r"NO STANDING"),
    ("no_parking", r"NO PARKING"),
    ("loading", r"LOADING|TRUCK|TAXI|BUS STOP|BUS LAYOVER"),
    ("limited_parking", r"HMP|METER|\bPARKING\b|\d\s*HR"),
]
NOISE_PATTERN = re.compile(r"PANEL|LOCATOR NUMBER")

# NYC State Plane feet, a little wider than the five boroughs. Anything outside is a bad coordinate.
CITY_BOUNDS = (910_000, 118_000, 1_070_000, 275_000)

# Sign records and LION sometimes name one street differently. These are tried only when the name as
# written is not in LION, so they can rescue a rejected sign but never move a matched one.
ORDINAL_WORDS = {
    "FIRST": "1", "SECOND": "2", "THIRD": "3", "FOURTH": "4", "FIFTH": "5", "SIXTH": "6",
    "SEVENTH": "7", "EIGHTH": "8", "NINTH": "9", "TENTH": "10", "ELEVENTH": "11", "TWELFTH": "12",
}
STREET_ALIASES = [("6 AVENUE", "AVENUE OF THE AMERICAS")]


def normalize_name(name):
    return " ".join(str(name).upper().split())


def alternative_names(key):
    """Other spellings of a street name, most likely first."""
    words = key.split()
    numbered = " ".join(ORDINAL_WORDS.get(w, w) for w in words)
    names = [numbered] if numbered != key else []
    for a, b in STREET_ALIASES:
        for name in [key, numbered]:
            names += [b] if name == a else [a] if name == b else []
    return list(dict.fromkeys(names))


def invalid_reasons(df):
    """Why each sign record cannot be placed on a curb, or "" if it can be tried."""
    x, y = df["sign_x_coord"], df["sign_y_coord"]
    x_min, y_min, x_max, y_max = CITY_BOUNDS
    return np.select(
        [
            x.isna() | y.isna(),
            ~(x.between(x_min, x_max) & y.between(y_min, y_max)),
            ~df["borough"].isin(BOROUGH_CODES),
            df["on_street"].isna(),
            ~df["side_of_street"].isin(SIDE_VECTORS),
        ],
        ["no_coordinates", "outside_city", "unknown_borough", "no_street_name", "no_side_of_street"],
        default="",
    )


def load_signs(csv_path):
    df = pd.read_csv(csv_path, low_memory=False)
    total = len(df)

    if "record_type" in df.columns:
        df = df[df["record_type"] == "Current"].copy()
    reasons = invalid_reasons(df)
    print(f"Records read: {total:,} | current: {len(df):,} | valid: {(reasons == '').sum():,}")
    for reason, count in pd.Series(reasons[reasons != ""]).value_counts().items():
        print(f"  {reason}: {count:,}")
    invalid = df[reasons != ""].assign(reject_reason=reasons[reasons != ""])
    df = df[reasons == ""].copy()

    df["street_key"] = df["on_street"].map(normalize_name)
    df["boro_code"] = df["borough"].map(BOROUGH_CODES)

    desc = df["sign_description"].fillna("")
    df["regulation"] = (
        desc.str.replace(r"\(SUPERSEDES[^)]*\)?", "", regex=True)
        .str.replace(r"\s*(<-+>|<-+|-+>)\s*", " ", regex=True)
        .str.split().str.join(" ")
    )
    arrow = desc.str.extract(r"(<-+>|<-+|-+>)")[0]
    df["arrow"] = np.where(
        arrow.isna(), "both",
        np.where(arrow.str.startswith("<") & arrow.str.endswith(">"), "both", "one_way"),
    )
    df = df[~desc.str.contains(NOISE_PATTERN)]
    return df, invalid


def load_lion(gdb_path, layer):
    lion = gpd.read_file(gdb_path, layer=layer)
    lion = lion.to_crs(NYC_STATE_PLANE)
    # FeatureTyp '0' is a real street; other values are rail, shoreline, bridges, etc.
    lion = lion[lion["FeatureTyp"] == "0"].copy()
    lion["street_key"] = lion["Street"].map(normalize_name)
    lion["geometry"] = lion.geometry.map(
        lambda g: linemerge(g) if g.geom_type == "MultiLineString" else g
    )
    lion = lion[lion.geometry.geom_type == "LineString"]
    return lion.reset_index(drop=True)


def match_signs_to_lion(signs, lion):
    # Match on street name and borough first, then take the nearest of those segments
    locations = signs.drop_duplicates(["boro_code", "street_key", "sign_x_coord", "sign_y_coord"])
    locations = locations[["boro_code", "street_key", "sign_x_coord", "sign_y_coord"]].copy()
    locations["lion_idx"] = -1
    locations["match_dist"] = np.inf

    lion_by_key = {}
    for boro in BOROUGH_CODES.values():
        in_boro = lion.index[(lion["LBoro"] == boro) | (lion["RBoro"] == boro)].to_numpy()
        for key, rows in pd.Series(in_boro).groupby(lion["street_key"].to_numpy()[in_boro]).indices.items():
            lion_by_key[(boro, key)] = in_boro[rows]
    lines = lion.geometry.values

    matched_idx = locations["lion_idx"].to_numpy().copy()
    matched_dist = locations["match_dist"].to_numpy().copy()
    x, y = locations["sign_x_coord"].to_numpy(), locations["sign_y_coord"].to_numpy()
    for key, rows in locations.groupby(["boro_code", "street_key"]).indices.items():
        boro, street = key
        names = [street, *alternative_names(street)]
        candidates = next((lion_by_key[boro, n] for n in names if (boro, n) in lion_by_key), None)
        if candidates is None:
            continue
        points = shapely.points(x[rows], y[rows])
        street_lines = lines[candidates]
        point_idx, line_idx = STRtree(street_lines).query_nearest(points, all_matches=False)
        matched_idx[rows[point_idx]] = candidates[line_idx]
        matched_dist[rows[point_idx]] = shapely.distance(points[point_idx], street_lines[line_idx])
    locations["lion_idx"], locations["match_dist"] = matched_idx, matched_dist

    matched = signs.merge(
        locations, on=["boro_code", "street_key", "sign_x_coord", "sign_y_coord"], how="left"
    )
    matched["reject_reason"] = np.where(
        matched["lion_idx"] < 0, "no_lion_street_name_match",
        np.where(matched["match_dist"] > MAX_MATCH_DISTANCE_FT, "too_far_from_lion_segment", ""),
    )
    return matched


def side_is_left(centerline, side):
    """Whether the sign's side of the street is to the left of the segment, or None if it does not fit."""
    # Shapely offsets to the left for positive distances, so pick the sign from the left normal.
    x0, y0 = centerline.coords[0]
    x1, y1 = centerline.coords[-1]
    dx, dy = x1 - x0, y1 - y0
    length = np.hypot(dx, dy)
    if length == 0:
        return None
    left_normal = (-dy / length, dx / length)
    sx, sy = SIDE_VECTORS[side]
    alignment = left_normal[0] * sx + left_normal[1] * sy
    if abs(alignment) < 0.2:
        return None
    return alignment > 0


def tangent_at(centerline, position_ft):
    a = centerline.interpolate(max(position_ft - 5, 0))
    b = centerline.interpolate(min(position_ft + 5, centerline.length))
    return b.x - a.x, b.y - a.y


def classify(text):
    for name, pattern in RULE_CLASSES:
        if re.search(pattern, text):
            return name
    return "other"


def strictest_class(texts):
    classes = [classify(t) for t in texts]
    for name, _ in RULE_CLASSES:
        if name in classes:
            return name
    return "other"


def sign_spans(signs, seg_len):
    """The stretch of curb each sign governs, as (start, end) feet along the segment.

    `signs` is a list of (position, direction, regulation). A regulation runs from its sign, in the
    direction of the arrow, to the next post carrying the same regulation, even if other signs stand
    between the two. Without such a post it runs to the next post of any kind, or the end of the block.
    """
    stops = sorted({pos for pos, _, _ in signs})
    by_regulation = {}
    for pos, _, regulation in signs:
        by_regulation.setdefault(regulation, set()).add(pos)

    spans = []
    for pos, direction, regulation in signs:
        same = by_regulation[regulation]
        later = [p for p in same if p > pos] or [p for p in stops if p > pos]
        earlier = [p for p in same if p < pos] or [p for p in stops if p < pos]
        start = pos if direction == "forward" else max(earlier, default=0.0)
        end = pos if direction == "backward" else min(later, default=seg_len)
        spans.append((start, end))
    return spans


def build_zones(group, centerline, width_ft, side):
    """Cut the curb for one segment side into pieces, each carrying the signs that govern it.

    `group` is a list of sign records (dicts).
    """
    offset_left = side_is_left(centerline, side)
    if offset_left is None:
        return None, "side_does_not_fit_segment_direction"

    distance = (width_ft / 2) * (1 if offset_left else -1)
    curb = shapely.offset_curve(centerline, distance)
    if curb.geom_type == "MultiLineString":
        curb = linemerge(curb)
    if curb.geom_type != "LineString" or curb.length == 0:
        return None, "curb_offset_failed"

    seg_len = centerline.length
    points = shapely.points([(sign["sign_x_coord"], sign["sign_y_coord"]) for sign in group])
    positions = shapely.line_locate_point(centerline, points).round(1).tolist()
    described = []
    for sign, pos in zip(group, positions):
        direction = "both"
        if sign["arrow"] == "one_way" and sign["arrow_direction"] in COMPASS_VECTORS:
            tx, ty = tangent_at(centerline, pos)
            cx, cy = COMPASS_VECTORS[sign["arrow_direction"]]
            direction = "forward" if tx * cx + ty * cy > 0 else "backward"
        described.append((pos, direction, sign["regulation"]))
    spans = [(start, end, sign) for (start, end), sign in zip(sign_spans(described, seg_len), group)]

    cuts = sorted({b for s, e, _ in spans for b in (s, e)})
    pieces = []   # [start, end, signs, texts]; neighbours with the same rules become one
    for start, end in zip(cuts[:-1], cuts[1:]):
        signs = [sign for s, e, sign in spans if s <= start and e >= end]
        if not signs:
            continue
        texts = list(dict.fromkeys(s["regulation"] for s in signs))
        if pieces and pieces[-1][1] == start and set(pieces[-1][3]) == set(texts):
            pieces[-1][1] = end
            pieces[-1][2] += signs
        else:
            pieces.append([start, end, signs, texts])

    zones = []
    for start, end, signs, texts in pieces:
        if end - start < MIN_ZONE_LENGTH_FT:
            continue
        geom = substring(curb, start / seg_len, end / seg_len, normalized=True)
        if geom.geom_type != "LineString" or geom.is_empty:
            continue
        first = signs[0]
        zones.append({
            "SegmentID": first["SegmentID"],
            "on_street": first["on_street"],
            "from_street": first["from_street"],
            "to_street": first["to_street"],
            "borough": first["borough"],
            "side_of_street": side,
            "start_ft": round(start, 1),
            "end_ft": round(end, 1),
            "rule_class": strictest_class(texts),
            "regulations": " | ".join(texts),
            "order_numbers": ", ".join(dict.fromkeys(s["order_number"] for s in signs)),
            "geometry": geom,
        })
    return zones, ""


def main():
    parser = argparse.ArgumentParser(description="Map parking regulations onto LION curb lines")
    parser.add_argument("--signs", default="data/Parking_Regulation_Locations_and_Signs_20261030.csv")
    parser.add_argument("--lion", default="data/lion/lion.gdb")
    parser.add_argument("--lion-layer", default="lion")
    parser.add_argument("--out", default="continuous_parking_zones.geojson")
    parser.add_argument("--rejects", default="rejected_signs.csv")
    args = parser.parse_args()

    signs, invalid = load_signs(args.signs)
    lion = load_lion(args.lion, args.lion_layer)
    print(f"LION street segments: {len(lion):,}")

    print("Matching parking signs to LION segments...")
    matched = match_signs_to_lion(signs, lion)
    rejected = matched[matched["reject_reason"] != ""].copy()
    good = matched[matched["reject_reason"] == ""].copy()
    good["lion_idx"] = good["lion_idx"].astype(int)
    good = good.merge(
        lion[["SegmentID", "StreetWidth_Min"]], left_on="lion_idx", right_index=True, how="left"
    )

    print("Cutting curb lines into regulated zones...")
    zones = []
    reasons = []
    # Plain records instead of a DataFrame per curb: pandas spends longer building 100,000 tiny tables than
    # the geometry takes
    curb_key = itemgetter("lion_idx", "side_of_street")
    records = good.sort_values(["lion_idx", "side_of_street"], kind="stable")[SIGN_COLUMNS].to_dict("records")
    lines = lion.geometry.values
    for (lion_idx, side), group in groupby(records, key=curb_key):
        group = list(group)
        width = group[0]["StreetWidth_Min"]
        if pd.isna(width) or width < 10:
            width = DEFAULT_STREET_WIDTH_FT
        result, reason = build_zones(group, lines[lion_idx], width, side)
        if result is None:
            reasons.append(pd.DataFrame(group).assign(reject_reason=reason))
        else:
            zones.extend(result)

    if reasons:
        rejected = pd.concat([rejected] + reasons)

    unplaced = len(rejected)
    rejected = pd.concat([invalid, rejected])

    gdf = gpd.GeoDataFrame(zones, geometry="geometry", crs=NYC_STATE_PLANE).to_crs("EPSG:4326")
    gdf.to_file(args.out, driver="GeoJSON")
    rejected.drop(columns=["lion_idx"], errors="ignore").to_csv(args.rejects, index=False)

    print(f"Sign records used: {len(signs) - unplaced:,} | rejected: {len(rejected):,}")
    print(rejected["reject_reason"].value_counts().to_string())
    print(f"Success! {len(gdf):,} curb zones saved to {args.out}.")


if __name__ == "__main__":
    main()
