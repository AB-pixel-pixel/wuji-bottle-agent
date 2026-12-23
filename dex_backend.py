"""An isolated DexJoCo-X primitive probe. No hardware transport."""
import json
import time
import numpy as np

from hexashell.benches.dexjoco_x import control, protocol
from hexashell.benches.dexjoco_x.sim import DexSim


def vec(x):
    x = np.asarray(x,float)
    if x.shape != (3,) or not np.isfinite(x).all() or np.max(abs(x))>5:
        raise ValueError("expected finite 3-vector within simulation bounds")
    return x


class Simulation:
    def __init__(self, trial):
        self.trial = trial
        self.sim = DexSim("bimanual_photograph")
        self.ex = None
        self.executed = set()

    def open(self):
        protocol.check_seed(self.sim.task,124778)
        self.sim.reset(124778)
        self.ex = control.Executor(self.sim)

    def dispatch(self, name, params, kwargs):
        if name not in ("state","hand","arc","reach","preview","fingers") or params:
            raise ValueError("unsupported simulation call")
        if set(kwargs) - {"side","xyz","R","point","center","axis","angle_rad","shape","amount","seconds"}:
            raise ValueError("unsupported parameters")
        if kwargs.get("side") != self.trial.side:
            raise ValueError("wrong hand")
        if self.sim.over or self.trial.step >= 32:
            raise ValueError("simulation ended")
        start = time.monotonic()
        self.trial.save("intent",dict(name=name,params=kwargs))
        try:
            value = getattr(self,name)(**kwargs)
            result = json.loads(json.dumps(value,default=lambda x:x.tolist(),allow_nan=False))
        except Exception as exc:
            self.trial.save("result",dict(error=type(exc).__name__,duration_ms=1000*(time.monotonic()-start)))
            self.trial.halt = "sim_error"
            raise
        self.trial.save("result",dict(name=name,value=result,step=self.sim.steps,
                                      duration_ms=1000*(time.monotonic()-start)))
        self.trial.step += 1
        return result

    def state(self,side):
        return dict(arm=self.sim.arm_q(side),fingers=self.sim.hand_q(side),
                    grasp=self.ex.point_now(side,"grasp"),tcp=self.sim.tcp(side),
                    steps=self.sim.steps)

    def preview(self,side,xyz,point="grasp",R=None):
        off = self.ex.offset(side,point)
        rot = self.ex.ref[side][:3,:3] if R is None else np.asarray(R,float)
        if (rot.shape!=(3,3) or not np.allclose(rot.T@rot,np.eye(3),atol=1e-6)
                or not np.isclose(np.linalg.det(rot),1)):
            raise ValueError("invalid rotation")
        goal = np.eye(4)
        goal[:3,:3] = rot
        goal[:3,3] = vec(xyz)-rot@off
        info = self.ex.reach(side,goal,off)
        ok = (info["lost_at"] is None and info["error_m"]<=control.BLOCKED_M
              and info["error_deg"]<=control.BLOCKED_DEG)
        return dict(kinematics_ok=ok,collision_checked=False,ik=info,goal=goal)

    reach = preview

    def hand(self,side,xyz,point="grasp",R=None):
        plan = self.preview(side,xyz,point,R)
        if not plan["kinematics_ok"]:
            return dict(executed=False,preview=plan)
        before = self.sim.steps
        result = self.ex.place(side,point,vec(xyz),R)
        if self.sim.steps>before and not result["sides"][side]["blocked"]:
            self.executed.add("hand")
        return dict(result=result,state=self.state(side))

    def fingers(self,side,shape,amount=1.,seconds=.6):
        if shape not in {"open",*control.SHAPE_TARGETS} or not (0<=amount<=1 and .1<=seconds<=3):
            raise ValueError("invalid shape, amount or duration")
        target = control.shape_targets(self.sim,side,shape,amount)
        result = self.ex.fingers(side,target,seconds)
        self.ex.shape[side] = shape
        if result["steps"] > 0 and not self.sim.over:
            self.executed.add("fingers")
        return dict(result=result,target=target,state=self.state(side))

    def arc(self,side,center,axis,angle_rad):
        axis = vec(axis)
        if np.linalg.norm(axis)<1e-8 or not 0<abs(angle_rad)<=np.pi:
            raise ValueError("invalid axis or angle")
        return self.ex.arc(side,vec(center),axis,angle_rad)
