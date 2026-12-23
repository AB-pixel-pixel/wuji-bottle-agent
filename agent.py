"""HexaShell entry point. No hardware publisher, simulator or model in smoke mode."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tempfile
from urllib.parse import urlsplit

from skills import DESTINATIONS, STAGES, Trial, operator

ROOT = Path(__file__).resolve().parent
PIN = "11d48444ca8a09413cb03fe9d6e2521d3e1e8fa3"


def prepare(source, folder):
    # Export committed files only. The worker imports proxies inside hexashell.
    if not (source / ".git").exists():
        raise ValueError("HexaShell checkout missing. Run bash deploy.sh or set --source.")
    archive = folder / "upstream.tar"
    subprocess.run(["git", "-C", str(source), "archive", "--format=tar",
                    "-o", str(archive), PIN, "hexashell"], check=True)
    subprocess.run(["tar", "-xf", str(archive), "-C", str(folder)], check=True)
    shutil.copyfile(ROOT / "proxy.py", folder / "hexashell/bottle_proxy.py")
    sys.path.insert(0, str(folder))


def validate(args):
    site = args.mode in ("operator", "guided", "site-check")
    if args.poses and not (args.calibration and args.ros_python and site):
        raise ValueError("poses require site mode, ROS and calibration ID")
    if site and not args.camera:
        raise ValueError("site modes require at least one --camera")
    if args.mode == "site-check" and not args.ros_python:
        raise ValueError("site-check requires --ros-python")
    if (args.ros_python or args.reference) and not site:
        raise ValueError("site feedback is disabled for synthetic runs")
    if args.reference and (not args.ros_python or args.mode == "site-check"):
        raise ValueError("--reference requires guided or operator mode with --ros-python")
    if (args.arm_topic or args.hand_topic or args.mapping or args.arm_mapping) and not args.ros_python:
        raise ValueError("ROS options require --ros-python")
    if args.camera and not site:
        raise ValueError("physical cameras require a site mode")
    if args.vision and args.mode != "operator":
        raise ValueError("vision requires operator mode, local inference and cameras")
    if site and any(s.endswith("=synthetic") for s in args.camera):
        raise ValueError("no synthetic camera in site modes")
    if args.mode in ("guided", "operator") and not sys.stdin.isatty():
        raise ValueError("guided and operator modes require an interactive terminal")


def check_site(args):
    """Record a short read-only preflight using the same inputs as a trial."""
    from capture import Capture
    from feedback import Feedback

    start_ns = time.monotonic_ns()
    capture = Capture(args.out, args.camera, start_ns)
    feedback = Feedback(args)
    args.out.mkdir(parents=True, exist_ok=False)
    failure = "interrupted"
    ready = False
    try:
        capture.start()
        feedback.start()
        _, first = capture.frames("start")
        deadline = time.monotonic() + args.seconds
        while time.monotonic() < deadline:
            feedback.check()
            capture.frames()
            time.sleep(min(.1, max(0, deadline - time.monotonic())))
        feedback.check()
        _, last = capture.frames("end")
        if any(last[name] <= index for name, index in first.items()):
            raise RuntimeError("camera frames did not advance")
        ready = True
        failure = None
    except (OSError, RuntimeError, ValueError) as exc:
        failure = str(exc)
    finally:
        capture.close()
        feedback.close()
        verdict = dict(mode="site-check", ready=ready and not capture.errors and not feedback.error,
                       error=failure, media_errors=capture.errors, feedback_error=feedback.error,
                       frames={name: row[0]+1 for name, row in capture.latest.items()},
                       side=args.side, item=args.item, pose_streams=bool(args.poses),
                       start_monotonic_ns=start_ns, hardware_commands=0, model_requests=0)
        report = args.out / "site-check.json"
        report.write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
        print(report)
        print(json.dumps(verdict))
    return 0 if verdict["ready"] else 1


def run(args):
    from hexashell.runtime.episode import Episode, Settings
    from hexashell.runtime.session import Session
    from hexashell.kernel.host import CallFailed
    from hexashell.runtime.llm import GatewayError

    from capture import Capture
    from feedback import Feedback
    from reference import compare, read_reference
    script = str(ROOT / "smoke.cells") if args.mode in ("smoke", "guided") else ""
    sim = args.mode in ("dex","dex-model")
    if args.mode == "dex":
        script = str(ROOT/"dex.cells")
    source = "simulation" if sim else ("human_report" if args.mode in ("operator","guided") else "synthetic")
    cfg = Settings(script=script, max_turns=args.turns, budget_s=args.seconds,
                   api_key_file="", request_timeout_s=60, stream=not args.no_stream)
    if not script:
        cfg.api_base = os.environ["HEXASHELL_API_BASE"]
        cfg.model = os.environ["HEXASHELL_MODEL"]
        cfg.api = args.api
        url = urlsplit(cfg.api_base)
        local = url.hostname in ("127.0.0.1", "::1")
        if (url.scheme not in ("https", "http") or not url.hostname or
                url.username is not None or url.query or url.fragment or
                (not local and (args.mode == "operator" or url.scheme != "https"))):
            raise ValueError("Use HTTPS for synthetic runs or loopback for operator mode")
        cfg.api_key()
    site = args.mode in ("operator", "guided")
    points = read_reference(args.reference, args.side, args.item) if args.reference else None
    feedback = Feedback(args)

    def confirmed(request):
        feedback.check()
        answer = operator(request)
        feedback.check()
        if time.monotonic() >= episode.deadline:
            return "unknown"
        return answer

    trial = Trial(args.out, args.item, args.side, confirmed if site else lambda _: "yes")
    specs = ["top=synthetic"] if args.mode == "smoke" else args.camera
    capture = Capture(trial.folder, specs, trial.start_ns)
    trial.capture = capture
    if sim:
        from dex_backend import Simulation
        trial.simulation = Simulation(trial)
        if script:
            cells = (ROOT/"dex.cells").read_text().replace("{side}",trial.side)
            cfg.script = str(trial.folder/"probe.cells")
            Path(cfg.script).write_text(cells)

    class Bottle(Session):
        bench = "bottle"
        proxy = "hexashell.bottle_proxy"
        deadline_budgets = 1

        def prompt_folder(self):
            return str(ROOT / ("sim_prompt" if sim else "prompts"))

        def open(self, settings, rec, attach):
            self.rec = rec
            self.attach = attach
            if sim:
                trial.simulation.open()

        def close(self):
            if sim:
                trial.simulation.sim.close()

        def start_pictures(self):
            return list(capture.frames()[0].items()) if args.vision else []

        @property
        def instruction(self):
            if sim:
                return f"Test hand and fingers on the {trial.side} hand in simulation."
            return f"{trial.side} hand, {trial.item} to {trial.destination}, mode {args.mode}"

        def card(self, settings):
            return self.instruction, trial.status()

        def dispatch(self, name, params, kwargs):
            try:
                result = trial.dispatch(name, params, kwargs)
            except Exception as exc:
                trial.halt = trial.halt or "tool_error"
                self.errors.append(type(exc).__name__)
                raise CallFailed("NotExecuted", "observation failed") from exc
            if args.vision and name == "look":
                for cam, img in capture.frames()[0].items():
                    self.attach("look", img, cam)
            self.rec.event(dict(kind="bottle_check", name=name, **result))
            return result

        @property
        def step(self):
            return trial.step

        @property
        def step_limit(self):
            return 32 if sim else len(STAGES)

        @property
        def verdict(self):
            return dict(trial.status(), step=self.step, step_limit=self.step_limit,
                        success=trial.status()["complete"], mode=args.mode,
                        source=source,
                        hardware_commands=0)

        @property
        def over(self):
            return trial.over

        def over_text(self):
            return json.dumps(self.verdict)

        def timing_note(self):
            return "Site checks are reported by a human. Synthetic checks use fixtures."

        def conclude(self, timeout_s):
            return self.verdict

    class LoggedEpisode(Episode):
        def _setup(self):
            super()._setup()
            if script:
                return
            # Keep the official gateway and serialization. Never resend a request.
            ask, post = self.gateway.ask, self.gateway._post
            count = 0
            sent = False

            def once(payload, timeout_s):
                nonlocal sent
                if sent:
                    raise GatewayError("automatic resend disabled", "refused")
                sent = True
                return post(payload, timeout_s)

            def logged(*a, **kw):
                nonlocal count, sent
                if count >= args.turns:
                    raise GatewayError("request budget exhausted", "refused")
                count += 1
                sent = False
                trial.save(f"request-{count:03d}", {"model": cfg.model, "n": count})
                start = time.monotonic()
                try:
                    reply = ask(*a, **kw)
                except BaseException as exc:
                    trial.save(f"failed-{count:03d}", dict(n=count, error=type(exc).__name__,
                                                          duration_s=time.monotonic()-start))
                    raise
                trial.save(f"reply-{count:03d}", dict(n=count, duration_s=time.monotonic()-start))
                return reply

            self.gateway.ask = logged
            self.gateway._post = once
            self.gateway.retries = 0

    info = {"task_name":"dex_probe","eval_seed":124778} if sim else {"task_name":"bottle","eval_seed":0}
    episode = LoggedEpisode(Bottle(info), cfg,
                            trial.folder / "episodes")
    trial.save("start", dict(mode=args.mode, upstream=PIN, cameras=list(capture.specs),
                             world=args.poses[-1] if args.poses else None, calibration=args.calibration,
                             start_monotonic_ns=trial.start_ns, ros=bool(args.ros_python),
                             reference=bool(points), vision=args.vision, seconds=args.seconds,
                             max_turns=args.turns,
                             **trial.status()))
    error = None
    try:
        capture.start()
        feedback.start()
        capture.frames("start")
        episode.run()
        feedback.check()
        capture.frames("end")
    except BaseException as exc:
        error = type(exc).__name__
        raise
    finally:
        capture.close()
        feedback.close()
        trial.save("summary", dict(mode=args.mode, error=error, end=episode.end,
                                   source=source,
                                   tokens=episode.tokens, cells=episode.cells,
                                   bench=info["task_name"], result_folder=str(episode.rec.dir.relative_to(trial.folder)),
                                   feedback_error=feedback.error, hardware_commands=0,
                                   errors=episode.errors, media_errors=capture.errors,
                                   frames={n:v[0]+1 for n,v in capture.latest.items()},
                                   turns=episode.turns, robot_calls=episode.robot_calls,
                                   **trial.status()))
    if points and not feedback.error:
        with feedback.path.open() as f:
            trial.save("reference_match", compare(points, f, args.side))
    path = episode.rec.dir / "result.json"
    result = json.loads(path.read_text())
    print(path)
    print(json.dumps({"verdict": result["verdict"], "end": result["end"],
                      "errors": result["errors"]}, ensure_ascii=False))
    return 0 if result["success"] and not result["errors"] and not capture.errors and not feedback.error else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["smoke", "model", "site-check", "guided", "operator", "dex", "dex-model"])
    p.add_argument("--poses",nargs=4,metavar=("PALM","OBJECT","COMMAND","WORLD"))
    p.add_argument("--calibration")
    p.add_argument("--camera", action="append", default=[], metavar="VIEW=INDEX_OR_RS:SERIAL")
    p.add_argument("--vision", action="store_true", help="share camera frames with local model")
    p.add_argument("--ros-python", help="Python with ROS 2 support, subscribes to arm and hand")
    p.add_argument("--mapping", type=Path, help="local mapping for hand joint names")
    p.add_argument("--arm-mapping", type=Path, help="local mapping for arm joint names")
    p.add_argument("--arm-topic")
    p.add_argument("--hand-topic")
    p.add_argument("--reference", type=Path, help="local reference from teach.py")
    p.add_argument("--out", type=Path, required=True, help="new local trial directory")
    p.add_argument("--source", type=Path, default=ROOT / "vendor/HexaShell")
    p.add_argument("--api", choices=["openai", "anthropic"], default="openai")
    p.add_argument("--no-stream", action="store_true")
    p.add_argument("--item", choices=DESTINATIONS, default="water")
    p.add_argument("--side", choices=["left", "right"], default="right")
    p.add_argument("--turns", type=int, default=16)
    p.add_argument("--seconds", type=int, help="run budget in seconds (site-check defaults to 3)")
    args = p.parse_args()
    if args.seconds is None:
        args.seconds = 3 if args.mode == "site-check" else 600
    if min(args.turns, args.seconds) < 1:
        p.error("positive budgets required")
    try:
        validate(args)
    except ValueError as exc:
        p.error(str(exc))
    if args.out.exists():
        p.error("--out must be a new trial directory")
    if args.mode == "site-check":
        return check_site(args)
    if args.mode in ("dex", "dex-model"):
        root = os.environ.get("DEXJOCO_X_ROOT") or str(ROOT / "local" / "dexjoco-x")
        if not (Path(root) / "evaluation" / "runtime.py").is_file():
            p.error("DexJoCo-X runtime missing. Run bash deploy.sh --dex or set DEXJOCO_X_ROOT.")
        os.environ["DEXJOCO_X_ROOT"] = str(Path(root).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        try:
            prepare(args.source, Path(tmp))
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            p.error(f"Could not prepare HexaShell at {PIN[:8]}: {exc}")
        return run(args)


if __name__ == "__main__":
    sys.exit(main())
