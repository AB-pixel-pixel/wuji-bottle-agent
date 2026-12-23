"""Extract a local single-hand reference from named LeRobot v2.1 columns."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import median

from skills import DESTINATIONS


def hand_names(side, command=False):
    prefix = side + ("_hand_cmd_" if command else "_hand_")
    return [f"{prefix}finger{f}_joint{j}" for f in range(1, 6) for j in range(1, 5)]


def reorder(names, values, expected):
    if len(names) != len(values) or len(set(names)) != len(names):
        raise ValueError("missing or duplicate joint labels")
    by_name = dict(zip(names, values))
    if not all(n in by_name and math.isfinite(by_name[n]) for n in expected):
        raise ValueError("incomplete or non-finite joint values")
    return [float(by_name[n]) for n in expected]


def extract(root, ep, side, item, markers):
    import pyarrow.parquet as pq

    info = json.loads((root / "meta/info.json").read_text())
    features = info["features"]
    if info["codebase_version"] != "v2.1" or not 0 <= ep < info["total_episodes"]:
        raise ValueError("expected a LeRobot v2.1 episode")
    semantics = json.loads((root / "meta/action_semantics.json").read_text())
    if semantics["action_semantics"]["hand_action"] != "absolute_joint_command":
        raise ValueError("unknown hand command convention")
    path = root / info["data_path"].format(episode_index=ep, episode_chunk=ep // info["chunks_size"])
    cols = ["episode_index", "frame_index", "timestamp", "observation.state", "action",
            "observation.source_age_s", "observation.action_source_age_s"]
    records = pq.read_table(path, columns=cols).to_pylist()
    if len(markers) != 4 or not 0 <= markers[0] < markers[1] < markers[2] < markers[3] < len(records):
        raise ValueError("expected open < contact < lift < released within one episode")
    samples = []
    for i in range(markers[0], markers[-1]+1):
        row = records[i]
        t = row["timestamp"]
        if (row["episode_index"] != ep or row["frame_index"] != i or not math.isfinite(t)
                or (samples and t <= samples[-1]["time_s"])):
            raise ValueError("discontinuous frame index or invalid timestamp")
        sample = {"frame": i, "time_s": t}
        for k, cmd in [("observation.state", False), ("action", True)]:
            key = "command" if cmd else "state"
            sample[key] = reorder(features[k]["names"], row[k], hand_names(side, cmd))
            age = "observation.action_source_age_s" if cmd else "observation.source_age_s"
            value = reorder(features[age]["names"], row[age], [side + ".hand_" + key])[0]
            if value < 0:
                raise ValueError("negative source age")
            sample[key + "_age_s"] = value
        samples.append(sample)
    return dict(kind="reference_only", episode=ep, side=side, item=item, units="rad",
                source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                joints=hand_names(side), markers=dict(zip(["open","contact","lift","released"], markers)),
                median_step_s=median(b["time_s"]-a["time_s"] for a,b in zip(samples,samples[1:])),
                samples=samples)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", type=Path)
    p.add_argument("--episode", type=int, required=True)
    p.add_argument("--side", choices=["left","right"], required=True)
    p.add_argument("--item", choices=DESTINATIONS, required=True)
    p.add_argument("--frames", type=int, nargs=4, required=True, metavar=("OPEN","CONTACT","LIFT","RELEASED"))
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    result = extract(args.dataset, args.episode, args.side, args.item, args.frames)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as f:
        json.dump(result, f, allow_nan=False)
    print("Reference only. Frames:", len(result["samples"]))


if __name__ == "__main__":
    main()
