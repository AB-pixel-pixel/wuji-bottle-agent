"""Loaded by the isolated HexaShell worker. All decisions stay on the host."""
class Robot:
    def __init__(self, rpc):
        self._rpc = rpc

    def look(self):
        return self._rpc("look", (), {})

    def state(self, side):
        return self._rpc("state", (), dict(side=side))

    def hand(self, side, xyz, point="grasp", R=None):
        return self._rpc("hand", (), dict(side=side, xyz=list(map(float, xyz)), point=point,
                                         R=None if R is None else [list(map(float,row)) for row in R]))

    def fingers(self, side, shape, amount=1., seconds=.6):
        return self._rpc("fingers", (), dict(side=side, shape=shape, amount=float(amount), seconds=float(seconds)))

    def preview(self, side, xyz, point="grasp", R=None):
        return self._rpc("preview", (), dict(side=side, xyz=list(map(float, xyz)), point=point,
                                            R=None if R is None else [list(map(float,row)) for row in R]))

    reach = preview

    def arc(self, side, center, axis, angle_rad):
        return self._rpc("arc", (), dict(side=side, center=list(map(float,center)),
                                        axis=list(map(float,axis)), angle_rad=float(angle_rad)))

    def find(self):
        return self._rpc("find", (), {})

    def measure(self):
        return self._rpc("measure", (), {})

    def open(self):
        return self._rpc("open", (), {})

    def grasp(self):
        return self._rpc("grasp", (), {})

    def holding(self):
        return self._rpc("holding", (), {})

    def lift(self):
        return self._rpc("lift", (), {})

    def transport(self):
        return self._rpc("transport", (), {})

    def release(self):
        return self._rpc("release", (), {})

    def verify_place(self):
        return self._rpc("verify_place", (), {})
