"""One object per trial. Only a trusted host supplies evidence."""
import json
import os
import time
from pathlib import Path

DESTINATIONS = {"water": "left_platform", "detergent": "right_basket",
                "dish_soap": "right_basket"}

STAGES = (
    ("find", "object_identified"),
    ("measure", "pose_and_clearance_checked"),
    ("open", "open_verified"),
    ("grasp", "opposing_contacts"),
    ("holding", "stable_contacts"),
    ("lift", "follows_hand_without_support"),
    ("holding", "stable_without_slip"),
    ("transport", "at_target_still_held"),
    ("release", "released_and_withdrawn"),
    ("verify_place", "stable_in_target_without_hand"),
)


class Trial:
    def __init__(self, folder, item, side, backend):
        self.item, self.side = item, side
        self.destination = DESTINATIONS[item]
        if side not in ("left", "right"):
            raise ValueError("invalid side")
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=False)
        self.backend = backend
        self.start_ns = time.monotonic_ns()
        self.capture = None
        self.simulation = None
        self.step = 0
        self.halt = None

    @property
    def over(self):
        if self.simulation:
            return self.halt is not None or self.step >= 32 or self.simulation.sim.over
        return self.halt is not None or self.step == len(STAGES)

    def status(self):
        if self.simulation:
            return dict(side=self.side,scene=self.simulation.sim.task,halt=self.halt,
                        complete=self.halt is None and self.simulation.executed == {"hand","fingers"},
                        executed=sorted(self.simulation.executed))
        return dict(item=self.item, side=self.side, destination=self.destination,
                    next=None if self.over else STAGES[self.step][0],
                    halt=self.halt, complete=self.step == len(STAGES))

    def save(self, kind, data):
        data = dict(data, unix_ns=time.time_ns(),
                    elapsed_ms=(time.monotonic_ns()-self.start_ns)/1e6)
        with (self.folder / f"{self.step:02d}-{kind}.json").open("x", encoding="utf8") as f:
            json.dump(data, f, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())

    def dispatch(self, name, params, kwargs):
        if self.simulation:
            return self.simulation.dispatch(name, params, kwargs)
        if params or kwargs or name not in {"look", *(s[0] for s in STAGES)}:
            self.halt = "invalid_call"
            raise ValueError("invalid observation call")
        return self.call(name)

    def call(self, name):
        if self.over or name == "look":
            return self.status()
        expected, evidence = STAGES[self.step]
        if name != expected:
            self.halt = "unexpected_stage"
            self.save("rejected", {"expected": expected})
            return self.status()
        request = dict(self.status(), check=evidence, stage=self.step)
        tic = time.monotonic_ns()
        try:
            before = self.capture.frames(f"{self.step:02d}-{name}-before")[1] if self.capture else {}
            self.save("intent", dict(request, camera_frames=before))
            answer = self.backend(request)
            if answer not in ("yes", "no", "unknown"):
                answer = "unknown"
            after = self.capture.frames(f"{self.step:02d}-{name}-after")[1] if self.capture else {}
            self.save("result", dict(request, answer=answer, camera_frames=after,
                                    duration_ms=(time.monotonic_ns()-tic)/1e6))
        except BaseException:
            self.halt = "unconfirmed"
            raise
        if answer != "yes":
            self.halt = evidence + ":" + answer
        else:
            self.step += 1
        return self.status()


def operator(request):
    """Only the operator observes the site. No command is published."""
    print(json.dumps(request), flush=True)
    return input("Site observation only. Confirm evidence [yes/no/unknown]: ").strip()
