"""Join neighbouring zones that carry the same rules, in the published borough files:

    python merge_zones.py

map_curb_lines.py now does this itself. This brings files made before that up to date without needing the
original signs CSV and LION.
"""
import glob
import json


def merge_neighbours(features):
    """Zones of one curb are stored in order along it, so a neighbour starts where the previous one ends."""
    merged = []
    for feature in features:
        line = feature["geometry"]["coordinates"]
        if merged:
            last = merged[-1]
            same = all(last["properties"][k] == feature["properties"][k]
                       for k in ("SegmentID", "side_of_street", "on_street"))
            rules = [set((f["properties"]["regulations"] or "").split(" | ")) for f in (last, feature)]
            if same and rules[0] == rules[1] and last["geometry"]["coordinates"][-1] == line[0]:
                last["geometry"]["coordinates"] += line[1:]
                continue
        merged.append(feature)
    return merged


def main():
    for path in sorted(glob.glob("zones/zones_*.geojson")):
        with open(path, encoding="utf-8") as f:
            features = json.load(f)["features"]
        merged = merge_neighbours(features)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"type": "FeatureCollection", "features": merged}, f, separators=(",", ":"), ensure_ascii=False)
        print(f"{path}: {len(features):,} -> {len(merged):,} zones")


if __name__ == "__main__":
    main()
