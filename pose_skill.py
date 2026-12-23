"""Build a local C-line reference from stamped site observations, never send it."""
import argparse
from bisect import bisect_left
import json
from pathlib import Path
import numpy as np


def transform(value):
    x,y,z,qx,qy,qz,w = value
    q = np.array([qx,qy,qz,w], float)
    if not np.isfinite(value).all() or abs(np.linalg.norm(q)-1) > 1e-3:
        raise ValueError("invalid pose")
    a,b,c,w = q/np.linalg.norm(q)
    T = np.eye(4)
    T[:3,:3] = [[1-2*(b*b+c*c),2*(a*b-c*w),2*(a*c+b*w)],
                [2*(a*b+c*w),1-2*(a*a+c*c),2*(b*c-a*w)],
                [2*(a*c-b*w),2*(b*c+a*w),1-2*(a*a+b*b)]]
    T[:3,3] = x,y,z
    return T


def stream(rows):
    stamps = [r["source_ns"] for r in rows]
    if not stamps or stamps[0] <= 0 or any(a>=b for a,b in zip(stamps,stamps[1:])):
        raise ValueError("missing or unordered stream")
    def nearest(t, tolerance):
        i = bisect_left(stamps,t)
        j = min((max(0,i-1),min(i,len(rows)-1)),key=lambda k:abs(t-stamps[k]))
        if abs(stamps[j]-t)>tolerance:
            raise ValueError("missing synchronized sample")
        return rows[j]
    return nearest


def vector(q,n):
    a = np.asarray(q,float)
    if a.shape != (n,) or not np.isfinite(a).all():
        raise ValueError("invalid joint vector")
    return a.tolist()


def build(folder, markers, tolerance_ms, outcome, slip):
    def read(name):
        with (folder/name).open() as f:
            return [json.loads(line) for line in f]
    meta, = read("00-start.json")
    if meta["mode"] not in ("guided","operator"):
        raise ValueError("expected site trial")
    hand = read("joints.jsonl")
    stream(hand)
    arm = stream(read("joints.arm.jsonl"))
    inputs = read("poses.jsonl")
    channels = {k:stream([r for r in inputs if r["kind"]==k])
                for k in ("palm","object","command")}
    pre,touch,closed,hold,release,end = markers
    if not (0<=pre<touch<closed<hold<release<end<len(hand) and 0<tolerance_ms<=100):
        raise ValueError("check markers or synchronization tolerance")
    samples = []
    for i in range(pre,end+1):
        row = hand[i]
        if row["side"] != meta["side"]:
            raise ValueError("wrong hand")
        t = row["source_ns"]
        if i>pre and t-hand[i-1]["source_ns"]>100_000_000:
            raise ValueError("hand feedback gap above 100 ms")
        batch = {k:fn(t,tolerance_ms*1e6) for k,fn in dict(channels,arm=arm).items()}
        if max([t]+[r["source_ns"] for r in batch.values()])-min([t]+[r["source_ns"] for r in batch.values()]) > tolerance_ms*1e6:
            raise ValueError("inter-stream skew")
        palm,obj = batch["palm"],batch["object"]
        if not palm["frame"] or palm["frame"]!=obj["frame"] or palm["frame"]!=meta["world"]:
            raise ValueError("pose frame mismatch")
        P,O = transform(palm["pose"]),transform(obj["pose"])
        samples.append(dict(index=i,source_ns=t,time_s=(t-hand[pre]["source_ns"])*1e-9,
            stamps={k:v["source_ns"] for k,v in batch.items()},
            arm=vector(batch["arm"]["state"],7),state=vector(row["state"],20),
            command=vector(batch["command"]["state"],20),
            T_world_palm=P.tolist(),T_world_object=O.tolist(),
            T_object_palm=(np.linalg.inv(O)@P).tolist()))
    def relative(i):
        return samples[i-pre]["T_object_palm"]
    v = np.array(relative(touch))[:3,3]-np.array(relative(pre))[:3,3]
    distance = float(np.linalg.norm(v))
    if not meta["calibration"] or distance<1e-6:
        raise ValueError("missing calibration or undefined approach")
    return dict(schema="bottle-skill-v1",side=meta["side"],item=meta["item"],
                world=meta["world"],calibration=meta["calibration"],markers=markers,
                outcome=outcome,slip=slip,source="operator_annotation",
                tolerance_ms=tolerance_ms,pregrasp_pose=relative(pre),
                grasp_relative_pose=relative(touch),hold_pose=relative(hold),
                approach_direction_object=(v/distance).tolist(),approach_m=distance,
                hand_open=samples[0]["command"],close_range=[touch-pre,closed-pre],
                release_range=[release-pre,end-pre],samples=samples)


def retarget(skill, world_object, side, item, calibration):
    if (skill["outcome"]!="success" or skill["slip"]!="no" or
        (side,item,calibration)!=(skill["side"],skill["item"],skill["calibration"])):
        raise ValueError("unconfirmed or incompatible reference")
    return {k:(transform(world_object)@skill[k]).tolist()
            for k in ("pregrasp_pose","grasp_relative_pose","hold_pose")}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("trial",type=Path)
    p.add_argument("--rows",type=int,nargs=6,required=True)
    p.add_argument("--max-ms",type=float,default=30)
    p.add_argument("--outcome",choices=["success","failure","unknown"],required=True)
    p.add_argument("--slip",choices=["yes","no","unknown"],required=True)
    args=p.parse_args()
    result=build(args.trial,args.rows,args.max_ms,args.outcome,args.slip)
    with (args.trial/"skill.json").open("x") as out:
        json.dump(result,out,allow_nan=False)
