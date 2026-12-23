"""Read-only ROS 2 hand-state capture. Never starts drivers or sends targets."""
import argparse
import json
import math
from pathlib import Path
import time

from teach import hand_names, reorder


def mapped_names(expected, mapping):
    if mapping is not None:
        if (not isinstance(mapping, dict) or set(mapping) != set(expected)
                or any(not isinstance(name, str) or not name for name in mapping.values())
                or len(set(mapping.values())) != len(expected)):
            raise ValueError("expected an explicit one-to-one map for all joints")
        return [mapping[n] for n in expected]
    return expected


def normalize(side, names, angles, mapping=None):
    return reorder(names, angles, mapped_names(hand_names(side), mapping))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--side", choices=["left","right"], required=True)
    p.add_argument("--topic")
    p.add_argument("--mapping", type=Path)
    p.add_argument("--arm-mapping", type=Path)
    p.add_argument("--duration", type=float, default=5)
    p.add_argument("--stop-file", type=Path)
    p.add_argument("--arm-topic")
    p.add_argument("--poses", nargs=4, metavar=("PALM","OBJECT","COMMAND","WORLD"))
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    if not math.isfinite(args.duration) or args.duration <= 0:
        p.error("duration must be positive")
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import JointState

    mapping = json.loads(args.mapping.read_text()) if args.mapping else None
    arm_mapping = json.loads(args.arm_mapping.read_text()) if args.arm_mapping else None
    arm_names = [f"{args.side}_fr3_joint{i}" for i in range(1, 8)]
    driver_arm_names = mapped_names(arm_names, arm_mapping)
    topic = args.topic or f"/{args.side}_hand/joint_states"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    previous = 0
    arm_previous = 0
    with args.out.open("x") as f, args.out.with_suffix(".arm.jsonl").open("x") as arm:
        def receive_arm(msg):
            nonlocal arm_previous
            q = reorder(msg.name, msg.position, driver_arm_names)
            stamp = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
            if stamp <= arm_previous:
                raise ValueError("invalid arm timestamp")
            arm_previous = stamp
            arm.write(json.dumps(dict(source_ns=stamp, received_ns=time.monotonic_ns(),
                                      joints=arm_names, state=q), allow_nan=False) + "\n")
            arm.flush()

        def receive(msg):
            nonlocal count, previous
            stamp = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
            if stamp <= previous:
                raise ValueError("missing or non-increasing source timestamp")
            previous = stamp
            row = dict(source_ns=stamp, received_ns=time.monotonic_ns(), side=args.side,
                       joints=hand_names(args.side),
                       state=normalize(args.side, msg.name, msg.position, mapping))
            f.write(json.dumps(row, allow_nan=False) + "\n")
            f.flush()
            count += 1

        rclpy.init(args=[])
        node = rclpy.create_node("bottle_hand_observer")
        poses = None
        try:
            if args.poses:
                from geometry_msgs.msg import PoseStamped
                palm, obj, cmd, world = args.poses
                poses = (args.out.parent/"poses.jsonl").open("x")
                pose_stamps = dict(palm=0, object=0, command=0)
                def record(kind,msg):
                    stamp = msg.header.stamp.sec*10**9 + msg.header.stamp.nanosec
                    if stamp <= pose_stamps[kind]:
                        raise ValueError(f"missing or non-increasing {kind} source timestamp")
                    pose_stamps[kind] = stamp
                    data = dict(source_ns=stamp,received_ns=time.monotonic_ns(),kind=kind)
                    if kind == "command":
                        data["state"] = normalize(args.side,msg.name,msg.position,mapping)
                    else:
                        if msg.header.frame_id != world:
                            raise ValueError("wrong world frame")
                        p,q = msg.pose.position,msg.pose.orientation
                        if not math.isclose(math.hypot(q.x, q.y, q.z, q.w), 1, abs_tol=1e-3):
                            raise ValueError(f"invalid {kind} quaternion")
                        data.update(frame=world,pose=[p.x,p.y,p.z,q.x,q.y,q.z,q.w])
                    poses.write(json.dumps(data,allow_nan=False)+"\n")
                    poses.flush()
                for kind, topic_name in (("palm",palm),("object",obj),("command",cmd)):
                    node.create_subscription(JointState if kind=="command" else PoseStamped,
                        topic_name,lambda msg,k=kind:record(k,msg),qos_profile_sensor_data)
            node.create_subscription(JointState, topic, receive, qos_profile_sensor_data)
            if args.arm_topic:
                node.create_subscription(JointState, args.arm_topic, receive_arm,
                                         qos_profile_sensor_data)
            end = time.monotonic() + args.duration
            while rclpy.ok() and time.monotonic() < end:
                if args.stop_file and args.stop_file.exists():
                    break
                rclpy.spin_once(node, timeout_sec=0.1)
        finally:
            if poses:
                poses.close()
            node.destroy_node()
            rclpy.shutdown()
    if count < 2:
        raise SystemExit("Insufficient hand feedback. Check topic, clock and driver.")
    print("Hand samples:", count)


if __name__ == "__main__":
    main()
