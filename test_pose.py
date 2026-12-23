import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np

from pose_skill import build,retarget


class PoseTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.write("00-start.json",[dict(side="right",item="water",world="table",
                                        mode="guided",calibration="v1")])
        self.poses = []
        h,a = [],[]
        for i in range(6):
            stamp = 10**9+i*30_000_000
            h.append(dict(source_ns=stamp,side="right",state=[i]*20))
            a.append(dict(source_ns=stamp,state=[i]*7))
            for key,x in (("palm",1.2-.1*min(i,1)),("object",1)):
                self.poses.append(dict(kind=key,frame="table",source_ns=stamp,
                                       pose=[x,0,0,0,0,0,1]))
            self.poses.append(dict(kind="command",source_ns=stamp,state=[i]*20))
        self.write("joints.jsonl",h)
        self.write("joints.arm.jsonl",a)

    def write(self,name,rows):
        (self.path/name).write_text("".join(json.dumps(x)+"\n" for x in rows))

    def skill(self):
        self.write("poses.jsonl",self.poses)
        return build(self.path,list(range(6)),10,"success","no")

    def test_retarget_rotation(self):
        skill = self.skill()
        a = .5**.5
        result = retarget(skill,[0,2,0,0,0,a,a],"right","water","v1")
        np.testing.assert_allclose(np.asarray(result["grasp_relative_pose"])[:3,3],[0,2.1,0],atol=1e-8)
        self.assertAlmostEqual(skill["approach_m"],.1)
        self.assertEqual(skill["samples"][3]["arm"],[3]*7)

    def test_gap(self):
        self.poses.pop(4)
        with self.assertRaises(ValueError):
            self.skill()

    def test_frame(self):
        self.poses[0]["frame"] = "other"
        with self.assertRaises(ValueError):
            self.skill()

    def test_slip(self):
        s = self.skill()
        s["slip"] = "unknown"
        with self.assertRaises(ValueError):
            retarget(s,[0,0,0,0,0,0,1],"right","water","v1")
