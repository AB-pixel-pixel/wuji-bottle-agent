"""Locate the pinned simulator and configure rendering before native imports."""
import ctypes
import os
from pathlib import Path
import subprocess

DEX_PIN = "39f7c25018f674232ffcf385a61b89a116fde02d"


def activate_renderer():
    renderer = os.environ.get("MUJOCO_GL") or "osmesa"
    os.environ["MUJOCO_GL"] = renderer
    if renderer in ("osmesa", "egl"):
        pyopengl = os.environ.get("PYOPENGL_PLATFORM")
        if pyopengl and pyopengl != renderer:
            raise ValueError("Set PYOPENGL_PLATFORM to match MUJOCO_GL or unset it.")
        os.environ["PYOPENGL_PLATFORM"] = renderer
    os.environ.setdefault("JAX_PLATFORMS", "cpu")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    if renderer == "osmesa":
        try:
            ctypes.CDLL("libOSMesa.so.8")
        except OSError as exc:
            raise ValueError("Install libosmesa6 (Debian/Ubuntu) for headless MuJoCo.") from exc


def configure_simulator(root):
    root = Path(root).expanduser().resolve()
    if not (root / ".git").exists() or not (root / "evaluation/runtime.py").is_file():
        raise ValueError("DexJoCo-X checkout missing. Run bash deploy.sh --dex or set DEXJOCO_X_ROOT.")
    git = ["git", "-C", str(root)]
    commit = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    if commit != DEX_PIN or subprocess.run([*git, "diff", "--quiet", "HEAD", "--"]).returncode:
        raise ValueError(f"DEXJOCO_X_ROOT must be an unmodified DexJoCo-X checkout at {DEX_PIN}.")
    activate_renderer()
    os.environ["DEXJOCO_X_ROOT"] = str(root)
