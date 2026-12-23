import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from skills import STAGES, Trial
from observe import normalize
from teach import hand_names
from reference import compare


class TrialTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)/"test"
        self.calls = []

    def make(self, answer="yes"):
        def backend(request):
            self.calls.append(request["next"])
            return answer
        return Trial(self.out, "water", "right", backend)

    def test_complete(self):
        trial = self.make()
        for name, _ in STAGES:
            trial.call(name)
        self.assertTrue(trial.status()["complete"])
        self.assertEqual(len(self.calls),10)
        self.assertEqual(len(list(self.out.glob("*-intent.json"))),10)

    def test_jump(self):
        trial = self.make()
        trial.call("transport")
        self.assertTrue(trial.over)
        self.assertFalse(self.calls)

    def test_no_lift_after_empty_grasp(self):
        trial = self.make()
        for name,_ in STAGES[:4]:
            trial.call(name)
        trial.backend = lambda _: "no"
        trial.call("holding")
        trial.call("lift")
        self.assertEqual(trial.halt, "stable_contacts:no")
        self.assertNotIn("lift", self.calls)

    def test_unknown_stops(self):
        trial = self.make("unknown")
        trial.call("find")
        trial.call("measure")
        self.assertEqual(self.calls, ["find"])

    def test_no_reuse(self):
        self.make()
        with self.assertRaises(FileExistsError):
            self.make()

    def test_interrupted(self):
        trial = self.make()
        trial.backend = lambda _: 1/0
        with self.assertRaises(ZeroDivisionError):
            trial.call("find")
        self.assertTrue(trial.over)
        self.assertTrue((self.out/"00-intent.json").exists())

    def test_sorted(self):
        names = hand_names("right")
        self.assertEqual(normalize("right", names[::-1], list(range(20))[::-1]), list(range(20)))

    def test_missing(self):
        for labels in ([], ["wrong"]*20, hand_names("left")):
            with self.assertRaises(ValueError):
                normalize("right", labels, [0]*20)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            normalize("right", hand_names("right"), [float("nan")]*20)

    def test_rms(self):
        row = dict(side="right", source_ns=1, joints=hand_names("right"), state=[1]*20)
        match = compare({"open":[0]*20},[json.dumps(row)],"right")
        self.assertEqual(match["open"]["rms_rad"], 1)


if __name__ == "__main__":
    unittest.main()
