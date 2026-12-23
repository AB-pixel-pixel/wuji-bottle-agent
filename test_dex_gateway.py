"""Loopback fixture for dex-model. Requires the external DexJoCo-X runtime."""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading


class Model(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        n = self.server.count
        if n:
            assert any(x["role"]=="tool" for x in body["messages"])
        fn = "python"
        blocks = [
            's=robot.state("right"); print(s)',
            'p=list(s["grasp"]); p[2]+=.012; print(robot.reach("right",p))',
            'print(robot.hand("right",p))',
            'print(robot.fingers("right",shape="wrap",amount=.25))',
            'print(robot.fingers("right",shape="open"))']
        if n < len(blocks):
            args = dict(code=blocks[n])
        else:
            fn = "finish"
            args = dict(status="keep_partial",summary="end of fixture")
        self.server.count += 1
        msg = dict(role="assistant",content="",tool_calls=[dict(id=str(n),type="function",
                   function=dict(name=fn,arguments=json.dumps(args)))])
        data = json.dumps(dict(choices=[dict(message=msg,finish_reason="tool_calls")])).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with HTTPServer(("127.0.0.1",0),Model) as srv:
        srv.count = 0
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        env = dict(os.environ,HEXASHELL_API_BASE=f"http://127.0.0.1:{srv.server_port}/v1",
                   HEXASHELL_MODEL="fixture",OPENAI_API_KEY="unused-fixture")
        cmd = [sys.executable, str(Path(__file__).with_name("agent.py")), "dex-model",
               "--no-stream", "--turns", "6", "--out", str(args.out)]
        if args.source is not None:
            cmd.extend(["--source", str(args.source)])
        subprocess.run(cmd, env=env, check=True, timeout=180)
        srv.shutdown()
        requests = list(args.out.glob("*-request-*.json"))
        replies = list(args.out.glob("*-reply-*.json"))
        assert len(requests) == len(replies) == srv.count == 6

    def result(name):
        return json.loads((args.out / name).read_text())["value"]

    start = result("00-result.json")
    moved = result("02-result.json")["state"]
    closed = result("03-result.json")["state"]
    assert moved["grasp"][2] - start["grasp"][2] > 0.005
    assert max(abs(a - b) for a, b in zip(closed["fingers"], moved["fingers"], strict=True)) > 0.1
