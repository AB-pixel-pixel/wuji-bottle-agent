"""Exercise upstream chat completions, tool round trips and sandbox on loopback."""
import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

from skills import STAGES

calls = ["look"] + [s[0] for s in STAGES]


class Fixture(BaseHTTPRequestHandler):
    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert {x["function"]["name"] for x in body["tools"]} == {"python", "finish"}
        i = self.server.count
        if i:
            assert any(m["role"] == "tool" for m in body["messages"])
        name = calls[i]
        self.server.count += 1
        fn = dict(name="python", arguments=json.dumps({"code": f"print(robot.{name}())"}))
        msg = dict(role="assistant", content="", tool_calls=[
            dict(id=f"c{i}", type="function", function=fn)])
        payload = json.dumps(dict(choices=[dict(message=msg,finish_reason="tool_calls")])).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", default="vendor/HexaShell")
    args = p.parse_args()
    with HTTPServer(("127.0.0.1",0),Fixture) as server, tempfile.TemporaryDirectory() as tmp:
        server.count = 0
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        env = dict(os.environ, HEXASHELL_API_BASE=f"http://127.0.0.1:{server.server_port}/v1",
                   HEXASHELL_MODEL="test-model", OPENAI_API_KEY="unused-fixture")
        out = Path(tmp)/"synthetic"
        subprocess.run([sys.executable, str(Path(__file__).with_name("agent.py")), "model",
                        "--no-stream", "--out", str(out), "--source", args.source],
                       env=env, check=True, timeout=60)
        server.shutdown()
        assert server.count == len(calls) == len(list(out.glob("*-request-*.json")))
        assert server.count == len(list(out.glob("*-reply-*.json")))
        print("Checked",server.count,"local HTTP requests")
