"""Draw the curbs to check by hand, and write them to eval/blocks.json:

    python eval/sample_blocks.py

300 curbs (one side of one street segment) drawn at random from every curb that carries signs, so a borough counts
as much as its share of the city. The draw is seeded, so it is repeatable. Do not redraw after seeing results.

The sample only holds curbs the matcher produced. Signs it rejected are counted in rejected_signs.csv instead, so
the score answers "when the map shows signs on a curb, are they right?" and not "does the map show every sign?".
"""
import json
import random
from pathlib import Path

ROOT = Path(__file__).parent.parent
SEED = 20270101
SIZE = 300


def main():
    curbs = {}
    for path in sorted((ROOT / "zones").glob("zones_*.geojson")):
        for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
            p = feature["properties"]
            curb = curbs.setdefault((path.stem, p["SegmentID"], p["side_of_street"], p["on_street"]), {
                "id": f"{p['SegmentID']}-{p['side_of_street']}",
                "borough": path.stem.removeprefix("zones_").replace("_", " ").title(),
                "street": " ".join(p["on_street"].split()),
                "from": " ".join((p["from_street"] or "").split()),
                "to": " ".join((p["to_street"] or "").split()),
                "side": p["side_of_street"],
                "zones": [],
            })
            curb["zones"].append({"line": feature["geometry"]["coordinates"], "signs": p["regulations"].split(" | ")})

    sample = random.Random(SEED).sample([curbs[key] for key in sorted(curbs)], SIZE)
    (ROOT / "eval" / "blocks.json").write_text(json.dumps({"seed": SEED, "blocks": sample}, indent=1), encoding="utf-8")
    print(f"{SIZE} of {len(curbs):,} curbs")


if __name__ == "__main__":
    main()
