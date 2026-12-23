"""Read-only ROS 2 hand-state capture. Never starts drivers or sends targets."""
import argparse
import json
import math
from pathlib import Path
import time

from teach import hand_names, reorder


def normalize(side, names, angles, mapping=None):
    expected = hand_names(side)
    if mapping is not None:
        if set(mapping) != set(expected) or len(set(mapping.values())) != 20:
            raise ValueError("expected an explicit one-to-one map for all twenty joints")
        expected = [mapping[n] for n in expected]
    return reorder(names, angles, expected)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--side", choices=["left","right"], required=True)
    p.add_argument("--topic")
    p.add_argument("--mapping", type=Path)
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
    topic = args.topic or f"/{args.side}_hand/joint_states"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    previous = 0
    arm_previous = 0
    with args.out.open("x") as f, args.out.with_suffix(".arm.jsonl").open("x") as arm:
        def receive_arm(msg):
            nonlocal arm_previous
            names = [f"{args.side}_fr3_joint{i}" for i in range(1,8)]
            q = reorder(msg.name, msg.position, names)
            stamp = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
            if stamp <= arm_previous:
                raise ValueError("invalid arm timestamp")
            arm_previous = stamp
            arm.write(json.dumps(dict(source_ns=stamp, received_ns=time.monotonic_ns(),
                                      joints=names, state=q), allow_nan=False) + "\n")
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
                def record(kind,msg):
                    stamp = msg.header.stamp.sec*10**9 + msg.header.stamp.nanosec
                    data = dict(source_ns=stamp,received_ns=time.monotonic_ns(),kind=kind)
                    if kind == "command":
                        data["state"] = normalize(args.side,msg.name,msg.position,mapping)
                    else:
                        if msg.header.frame_id != world:
                            raise ValueError("wrong world frame")
                        p,q = msg.pose.position,msg.pose.orientation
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
