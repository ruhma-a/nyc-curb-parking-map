"""The curb matcher, on small made-up streets. Needs no data files:  pytest tests/test_matcher.py"""
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import map_curb_lines as m  # noqa: E402
from merge_zones import merge_neighbours  # noqa: E402

# A 300 ft block running north, 40 ft wide, in real State Plane coordinates
X, Y = 990_000, 220_000
NORTHBOUND = LineString([(X, Y), (X, Y + 300)])
SWEEP, METER, BUS = "NO PARKING MONDAY 8AM-9AM", "2 HMP 9AM-7PM", "NO STANDING BUS STOP"


def sign(position, regulation=SWEEP, arrow=None, **changes):
    """A sign on the east curb. `arrow` is the compass direction of a one-way arrow."""
    return {
        "sign_x_coord": X + 20, "sign_y_coord": Y + position, "regulation": regulation,
        "arrow": "one_way" if arrow else "both", "arrow_direction": arrow,
        "SegmentID": "0001", "on_street": "TEST STREET", "from_street": "A", "to_street": "B",
        "borough": "Manhattan", "order_number": f"P-{position}", **changes,
    }


def zones(*signs, line=NORTHBOUND, side="E", width=40):
    built, reason = m.build_zones(pd.DataFrame(signs), line, width, side)
    assert reason == ""
    return built


def extents(built):
    return [(z["start_ft"], z["end_ft"], z["regulations"]) for z in built]


# --- how far each sign reaches ---

def test_a_lone_sign_without_an_arrow_covers_the_block():
    assert extents(zones(sign(100))) == [(0, 300, SWEEP)]


@pytest.mark.parametrize("arrow, expected", [("North", (100, 300)), ("South", (0, 100))])
def test_a_one_way_arrow_covers_one_direction(arrow, expected):
    assert extents(zones(sign(100, arrow=arrow))) == [(*expected, SWEEP)]


def test_arrows_follow_the_compass_when_the_segment_is_drawn_southward():
    southbound = LineString(NORTHBOUND.coords[::-1])
    (zone,) = zones(sign(100, arrow="North"), line=southbound)
    assert zone["geometry"].bounds[1] == pytest.approx(Y + 100)
    assert zone["geometry"].bounds[3] == pytest.approx(Y + 300)


def test_facing_arrows_leave_the_rest_of_the_block_alone():
    assert extents(zones(sign(50, arrow="North"), sign(200, arrow="South"))) == [(50, 200, SWEEP)]


def test_arrows_pointing_away_from_each_other_leave_a_gap():
    assert extents(zones(sign(50, arrow="South"), sign(200, arrow="North"))) == [(0, 50, SWEEP), (200, 300, SWEEP)]


def test_a_rule_continues_past_other_signs_to_its_closing_sign():
    built = zones(sign(50, arrow="North"), sign(100, METER, "North"), sign(150, METER, "South"), sign(200, arrow="South"))
    assert extents(built) == [(50, 100, SWEEP), (100, 150, f"{SWEEP} | {METER}"), (150, 200, SWEEP)]


def test_without_a_closing_sign_a_rule_stops_at_the_next_post():
    built = zones(sign(50, arrow="North"), sign(120, BUS, "North"))
    assert extents(built) == [(50, 120, SWEEP), (120, 300, BUS)]


def test_neighbouring_pieces_with_the_same_rules_are_one_zone():
    (zone,) = zones(sign(50), sign(150), sign(250))
    assert (zone["start_ft"], zone["end_ft"]) == (0, 300)
    assert zone["order_numbers"] == "P-50, P-150, P-250"


def test_signs_are_ordered_by_position_not_by_row():
    signs = [sign(50, arrow="North"), sign(200, arrow="South"), sign(200, METER, "North")]
    assert extents(zones(*signs)) == extents(zones(*signs[::-1]))


def test_slivers_shorter_than_a_foot_are_dropped():
    assert extents(zones(sign(100, arrow="North"), sign(100.5, arrow="South"))) == []


# --- which side of the street ---

@pytest.mark.parametrize("line, side, dx, dy", [
    (NORTHBOUND, "E", 20, 0),
    (NORTHBOUND, "W", -20, 0),
    (LineString([(X, Y), (X + 300, Y)]), "N", 0, 20),
    (LineString([(X, Y), (X + 300, Y)]), "S", 0, -20),
    (LineString([(X + 300, Y), (X, Y)]), "N", 0, 20),
])
def test_the_curb_is_half_the_width_towards_the_sign_side(line, side, dx, dy):
    (zone,) = zones(sign(0), line=line, side=side)
    center, curb = line.centroid, zone["geometry"].centroid
    assert (curb.x - center.x, curb.y - center.y) == pytest.approx((dx, dy))


def test_a_side_that_does_not_fit_the_street_is_rejected():
    built, reason = m.build_zones(pd.DataFrame([sign(100)]), NORTHBOUND, 40, "N")
    assert built is None and reason == "side_does_not_fit_segment_direction"


# --- matching signs to segments ---

def lion(*rows):
    return gpd.GeoDataFrame(
        [{"street_key": name, "LBoro": boro, "RBoro": boro, "geometry": line} for name, boro, line in rows],
        geometry="geometry", crs=m.NYC_STATE_PLANE)


def match(street, rows, x=X + 20, boro=1):
    signs = pd.DataFrame([{"boro_code": boro, "street_key": street, "sign_x_coord": x, "sign_y_coord": Y + 100}])
    return m.match_signs_to_lion(signs, lion(*rows)).iloc[0]


CROSSING = LineString([(X + 25, Y), (X + 25, Y + 300)])


def test_the_named_street_wins_over_a_closer_one():
    assert match("MAIN STREET", [("SIDE STREET", 1, CROSSING), ("MAIN STREET", 1, NORTHBOUND)])["lion_idx"] == 1


def test_the_nearest_segment_of_the_street_wins():
    far = LineString([(X, Y + 300), (X, Y + 600)])
    assert match("MAIN STREET", [("MAIN STREET", 1, far), ("MAIN STREET", 1, NORTHBOUND)])["lion_idx"] == 1


def test_a_street_of_the_same_name_in_another_borough_is_not_used():
    assert match("MAIN STREET", [("MAIN STREET", 3, NORTHBOUND)])["reject_reason"] == "no_lion_street_name_match"


def test_a_sign_far_from_its_street_is_rejected():
    assert match("MAIN STREET", [("MAIN STREET", 1, NORTHBOUND)], x=X + 101)["reject_reason"] == "too_far_from_lion_segment"


@pytest.mark.parametrize("on_sign, in_lion", [
    ("THIRD AVENUE", "3 AVENUE"),
    ("6 AVENUE", "AVENUE OF THE AMERICAS"),
    ("SIXTH AVENUE", "AVENUE OF THE AMERICAS"),
    ("AVENUE OF THE AMERICAS", "6 AVENUE"),
])
def test_other_names_for_a_street_are_tried(on_sign, in_lion):
    assert match(on_sign, [(in_lion, 1, NORTHBOUND)])["reject_reason"] == ""


def test_another_name_is_not_tried_when_the_street_exists():
    assert match("THIRD AVENUE", [("3 AVENUE", 1, NORTHBOUND), ("THIRD AVENUE", 1, NORTHBOUND)])["lion_idx"] == 1


# --- reading the signs file ---

def read(tmp_path, **changes):
    row = {"record_type": "Current", "order_number": "P-1", "borough": "Queens", "on_street": "MAIN  STREET",
           "from_street": "A", "to_street": "B", "side_of_street": "E", "sign_description": "NO PARKING ANYTIME",
           "arrow_direction": None, "sign_x_coord": X, "sign_y_coord": Y, **changes}
    path = tmp_path / "signs.csv"
    pd.DataFrame([row]).to_csv(path, index=False)
    return m.load_signs(path)


@pytest.mark.parametrize("changes, reason", [
    ({"sign_x_coord": None}, "no_coordinates"),
    ({"sign_x_coord": 0, "sign_y_coord": 0}, "outside_city"),
    ({"borough": "Yonkers"}, "unknown_borough"),
    ({"on_street": None}, "no_street_name"),
    ({"side_of_street": None}, "no_side_of_street"),
])
def test_a_record_that_cannot_be_placed_is_kept_with_a_reason(tmp_path, changes, reason):
    signs, invalid = read(tmp_path, **changes)
    assert signs.empty and list(invalid["reject_reason"]) == [reason]


def test_replaced_signs_are_ignored(tmp_path):
    signs, invalid = read(tmp_path, record_type="Historical")
    assert signs.empty and invalid.empty


@pytest.mark.parametrize("text, arrow, regulation", [
    ("NO PARKING ANYTIME -->", "one_way", "NO PARKING ANYTIME"),
    ("NO PARKING ANYTIME <->", "both", "NO PARKING ANYTIME"),
    ("NO PARKING ANYTIME", "both", "NO PARKING ANYTIME"),
    ("NO PARKING ANYTIME --> (SUPERSEDES SP-1A)", "one_way", "NO PARKING ANYTIME"),
])
def test_arrows_are_read_and_removed_from_the_text(tmp_path, text, arrow, regulation):
    signs, _ = read(tmp_path, sign_description=text)
    assert (signs.iloc[0]["arrow"], signs.iloc[0]["regulation"]) == (arrow, regulation)


@pytest.mark.parametrize("texts, expected", [
    (["NO PARKING 8AM-9AM", "NO STANDING ANYTIME"], "no_standing"),
    (["2 HMP 9AM-7PM", "TRUCK LOADING ONLY"], "loading"),
    (["2 HMP 9AM-7PM"], "limited_parking"),
    (["WELCOME"], "other"),
])
def test_the_strictest_rule_names_the_zone(texts, expected):
    assert m.strictest_class(texts) == expected


# --- merging published zones ---

def published(rules, *points, segment="1"):
    return {"geometry": {"coordinates": [list(p) for p in points]},
            "properties": {"SegmentID": segment, "side_of_street": "E", "on_street": "S", "regulations": rules}}


def test_merging_joins_touching_zones_with_the_same_rules():
    (zone,) = merge_neighbours([published("A | B", (0, 0), (0, 1)), published("B | A", (0, 1), (0, 2))])
    assert zone["geometry"]["coordinates"] == [[0, 0], [0, 1], [0, 2]]


@pytest.mark.parametrize("second", [
    published("B", (0, 1), (0, 2)),                 # other rules
    published("A", (0, 1.5), (0, 2)),               # a gap between them
    published("A", (0, 1), (0, 2), segment="2"),    # another segment
])
def test_merging_leaves_other_zones_apart(second):
    assert len(merge_neighbours([published("A", (0, 0), (0, 1)), second])) == 2


# --- scoring the hand check ---

def test_unclear_curbs_are_left_out_of_the_score():
    from eval.score_blocks import report
    answers = {"1": "right", "2": "right", "3": "extent", "4": "side", "5": "unclear"}
    text = report("Test", answers, 300)
    assert "Curbs checked: 4 of 300 (1 could not be seen)" in text
    assert "Signs on the right curb: 3/4 = 75.0%" in text
    assert "Right curb and right stretch: 2/4 = 50.0%" in text
