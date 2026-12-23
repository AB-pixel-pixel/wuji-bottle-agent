"""HexaShell entry point. No hardware publisher or model in smoke mode."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

from skills import DESTINATIONS, STAGES, Trial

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


def model_config(args):
    required = ("HEXASHELL_API_BASE", "HEXASHELL_MODEL", "OPENAI_API_KEY")
    missing = [name for name in required if not os.environ.get(name, "").strip()]
    if missing:
        raise ValueError("Set " + ", ".join(missing) + " for model mode.")
    if args.api == "anthropic" and args.no_stream:
        raise ValueError("The Anthropic gateway requires streaming. Remove --no-stream.")
    api_base = os.environ["HEXASHELL_API_BASE"].strip()
    try:
        url = urlsplit(api_base)
        port = url.port
    except ValueError:
        raise ValueError("Invalid HEXASHELL_API_BASE URL.") from None
    local = url.hostname in ("127.0.0.1", "::1")
    if (url.scheme not in ("https", "http") or not url.hostname or port == 0
            or url.username is not None or url.query or url.fragment
            or (not local and url.scheme != "https")):
        raise ValueError("Set HEXASHELL_API_BASE to an HTTPS API base or HTTP on loopback.")
    return dict(api_base=api_base, model=os.environ["HEXASHELL_MODEL"].strip(), api=args.api)


def run(args, model):
    from hexashell.runtime.episode import Episode, Settings
    from hexashell.runtime.session import Session
    from hexashell.kernel.host import CallFailed
    from hexashell.runtime.llm import GatewayError

    from capture import Capture
    script = str(ROOT / "smoke.cells") if args.mode == "smoke" else ""
    sim = args.mode in ("dex", "dex-model")
    if args.mode == "dex":
        script = str(ROOT / "dex.cells")
    source = "simulation" if sim else "synthetic"
    cfg = Settings(script=script, max_turns=args.turns, budget_s=args.seconds,
                   api_key_file="", request_timeout_s=60, stream=not args.no_stream, **model)

    trial = Trial(args.out, args.item, args.side, lambda _: "yes")
    specs = ["top=synthetic"] if args.mode == "smoke" else []
    capture = Capture(trial.folder, specs, trial.start_ns)
    trial.capture = capture
    runtime = {}
    if sim:
        from dex_backend import Simulation
        from dex_runtime import DEX_PIN
        runtime = dict(dexjoco_x=DEX_PIN, renderer=os.environ["MUJOCO_GL"])
        trial.simulation = Simulation(trial)
        if script:
            cells = (ROOT / "dex.cells").read_text().replace("{side}", trial.side)
            cfg.script = str(trial.folder / "probe.cells")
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
            return []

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
            return "Synthetic checks use fixtures."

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
                             start_monotonic_ns=trial.start_ns, seconds=args.seconds,
                             max_turns=args.turns,
                             **runtime,
                             **trial.status()))
    error = None
    try:
        capture.start()
        capture.frames("start")
        episode.run()
        capture.frames("end")
    except BaseException as exc:
        error = type(exc).__name__
        raise
    finally:
        capture.close()
        trial.save("summary", dict(mode=args.mode, error=error, end=episode.end,
                                   source=source,
                                   tokens=episode.tokens, cells=episode.cells,
                                   bench=info["task_name"], result_folder=str(episode.rec.dir.relative_to(trial.folder)),
                                   hardware_commands=0,
                                   errors=episode.errors, media_errors=capture.errors,
                                   frames={n:v[0]+1 for n,v in capture.latest.items()},
                                   turns=episode.turns, robot_calls=episode.robot_calls,
                                   **trial.status()))
    path = episode.rec.dir / "result.json"
    result = json.loads(path.read_text())
    print(path)
    print(json.dumps({"verdict": result["verdict"], "end": result["end"],
                      "errors": result["errors"]}, ensure_ascii=False))
    return 0 if result["success"] and not result["errors"] and not capture.errors else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["smoke", "model", "dex", "dex-model"])
    p.add_argument("--out", type=Path, required=True, help="new local trial directory")
    p.add_argument("--source", type=Path, default=ROOT / "vendor/HexaShell")
    p.add_argument("--api", choices=["openai", "anthropic"], default="openai")
    p.add_argument("--no-stream", action="store_true")
    p.add_argument("--item", choices=DESTINATIONS, default="water")
    p.add_argument("--side", choices=["left", "right"], default="right")
    p.add_argument("--turns", type=int, default=16)
    p.add_argument("--seconds", type=int, default=600)
    args = p.parse_args()
    if min(args.turns, args.seconds) < 1:
        p.error("positive budgets required")
    if args.out.exists():
        p.error("--out must be a new trial directory")
    try:
        model = model_config(args) if args.mode in ("model", "dex-model") else {}
        if args.mode in ("dex", "dex-model"):
            from dex_runtime import configure_simulator
            configure_simulator(os.environ.get("DEXJOCO_X_ROOT") or ROOT / "local/dexjoco-x")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))
    with tempfile.TemporaryDirectory() as tmp:
        try:
            prepare(args.source, Path(tmp))
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            p.error(f"Could not prepare HexaShell at {PIN[:8]}: {exc}")
        return run(args, model)


if __name__ == "__main__":
    sys.exit(main())
