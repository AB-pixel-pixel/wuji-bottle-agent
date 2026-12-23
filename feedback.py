"""Optional ROS subscriber in its own Python environment."""
import json
import os
from pathlib import Path
import subprocess
import time


class Feedback:
    def __init__(self, args):
        self.args = args
        self.proc = None
        self.path = args.out / "joints.jsonl"
        self.stop = args.out / "observer.stop"
        self.log = None
        self.error = None

    def start(self):
        a = self.args
        if not a.ros_python:
            return
        cmd = [a.ros_python, str(Path(__file__).with_name("observe.py")),
               "--side", a.side, "--out", str(self.path),
               "--stop-file", str(self.stop), "--duration", str(a.seconds+60),
               "--arm-topic", a.arm_topic or f"/{a.side}/joint_states"]
        if a.mapping:
            cmd.extend(["--mapping", str(a.mapping)])
        if a.arm_mapping:
            cmd.extend(["--arm-mapping", str(a.arm_mapping)])
        if a.poses:
            cmd.extend(["--poses", *a.poses])
        if a.hand_topic:
            cmd.extend(["--topic", a.hand_topic])
        self.log = (a.out/"observer.log").open("x")
        env = {k:v for k,v in os.environ.items() if not k.endswith("API_KEY")}
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT, env=env)
        deadline = time.monotonic()+10
        while self.proc.poll() is None and time.monotonic()<deadline:
            if self.ready():
                return
            time.sleep(.05)
        msg = "hand, arm, palm, object or command" if a.poses else "hand or arm"
        raise RuntimeError(f"Missing or stale {msg} feedback. See observer.log.")

    def ready(self):
        if self.args.poses:
            path = self.path.parent/"poses.jsonl"
            if not path.exists():
                return False
            with path.open("rb") as f:
                offset = max(0,path.stat().st_size-262144)
                f.seek(offset)
                lines = f.read().split(b"\n")[int(offset>0):-1]
            now = time.monotonic_ns()
            fresh = {r["kind"] for r in map(json.loads, lines)
                     if now-r["received_ns"] < 1_000_000_000}
            if fresh != {"palm","object","command"}:
                return False
        for path in (self.path, self.path.with_suffix(".arm.jsonl")):
            if not path.exists() or not path.stat().st_size:
                return False
            with path.open("rb") as f:
                f.seek(max(0, path.stat().st_size-8192))
                rows = f.read().split(b"\n")
                if len(rows) < 3:
                    return False
                last = json.loads(rows[-2])
                if time.monotonic_ns()-last["received_ns"] > 1_000_000_000:
                    return False
        return True

    def check(self):
        if self.proc and (self.proc.poll() is not None or not self.ready()):
            self.error = "feedback_lost"
            raise RuntimeError("feedback missing or stale")

    def close(self):
        try:
            if self.proc:
                self.stop.touch()
                try:
                    if self.proc.wait(timeout=5) != 0:
                        self.error = self.error or "observer_exit"
                except subprocess.TimeoutExpired:
                    self.error = self.error or "observer_timeout"
                    self.proc.terminate()
                    try:
                        self.proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.proc.kill()
                        self.proc.wait()
        finally:
            if self.log:
                self.log.close()
