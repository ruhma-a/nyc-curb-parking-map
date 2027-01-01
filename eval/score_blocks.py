"""Score the hand-checked curbs:  python eval/score_blocks.py eval/blocks.human.json [--write]"""
import json
import math
import sys
from collections import Counter
from pathlib import Path

ANSWERS = {
    "right": "signs are on the right curb",
    "extent": "right curb, wrong stretch of it",
    "side": "wrong side of the street",
    "block": "wrong block or street",
}


def wilson(correct, total, z=1.96):
    """95% interval that stays sensible near 0% and 100%."""
    p, d = correct / total, 1 + z * z / total
    mid = (p + z * z / (2 * total)) / d
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def report(labeler, answers, sample_size):
    counts = Counter(answers.values())
    checked = sum(counts[name] for name in ANSWERS)
    lines = [f"Checked by: {labeler}", f"Curbs checked: {checked} of {sample_size} ({counts['unclear']} could not be seen)"]
    if checked:
        placed = counts["right"] + counts["extent"]
        for title, correct in [("Signs on the right curb", placed), ("Right curb and right stretch", counts["right"])]:
            low, high = wilson(correct, checked)
            lines.append(f"{title}: {correct}/{checked} = {correct / checked:.1%} (95% CI {low:.1%} to {high:.1%})")
        lines += [f"  {text}: {counts[name]}" for name, text in ANSWERS.items()]
    return "\n".join(lines) + "\n"


def main():
    path = Path(sys.argv[1])
    data = json.loads(path.read_text(encoding="utf-8"))
    sample = json.loads((Path(__file__).parent / "blocks.json").read_text(encoding="utf-8"))["blocks"]
    ids = {block["id"] for block in sample}
    text = report(data["labeler"], {k: v for k, v in data["answers"].items() if k in ids}, len(sample))
    print(text)
    if "--write" in sys.argv:
        path.with_suffix(".report.txt").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
