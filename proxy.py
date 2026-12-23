"""Loaded by the isolated HexaShell worker. All decisions stay on the host."""
class Robot:
    def __init__(self, rpc):
        self._rpc = rpc

    def look(self):
        return self._rpc("look", (), {})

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
