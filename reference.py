"""Local diagnostics. A small joint error never proves contact or grasp."""
import argparse
import json
from math import sqrt
from pathlib import Path

from teach import hand_names, reorder


def read_reference(path, side, item):
    ref = json.loads(path.read_text())
    if (ref["kind"] != "reference_only" or ref["units"] != "rad" or
            ref["side"] != side or ref["item"] != item):
        raise ValueError("wrong reference type, unit, hand or object")
    points = {}
    for name in ("open", "contact", "lift", "released"):
        idx = ref["markers"][name] - ref["markers"]["open"]
        if idx < 0 or idx >= len(ref["samples"]):
            raise ValueError("missing landmark")
        sample = ref["samples"][idx]
        if sample["frame"] != ref["markers"][name]:
            raise ValueError("inconsistent landmark")
        points[name] = reorder(ref["joints"], sample["state"], hand_names(side))
    return points


def compare(points, log, side):
    nearest = {}
    previous = 0
    for i, line in enumerate(log):
        row = json.loads(line)
        if row["side"] != side or row["source_ns"] <= previous:
            raise ValueError("wrong hand or unordered samples")
        previous = row["source_ns"]
        q = reorder(row["joints"], row["state"], hand_names(side))
        for label, target in points.items():
            error = sqrt(sum((a-b)**2 for a,b in zip(q,target))/20)
            if label not in nearest or error < nearest[label]["rms_rad"]:
                nearest[label] = dict(row=i, rms_rad=error)
    if not nearest:
        raise ValueError("no data")
    return nearest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference", type=Path)
    p.add_argument("observation", type=Path)
    p.add_argument("--side", choices=["left", "right"], required=True)
    p.add_argument("--item", required=True)
    args = p.parse_args()
    points = read_reference(args.reference, args.side, args.item)
    with args.observation.open() as f:
        print(json.dumps(compare(points, f, args.side), indent=2))
