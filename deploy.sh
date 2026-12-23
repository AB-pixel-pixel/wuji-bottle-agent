#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

usage() {
    echo "Usage: bash deploy.sh [--dex] [--realsense] [--parquet]"
    echo "PYTHON_BIN defaults to python3.11. DEXJOCO_X_ROOT can point to a local pinned checkout."
}

dex=0
extra=()
for arg in "$@"; do
    case "$arg" in
        --dex) dex=1 ;;
        --realsense) extra+=(pyrealsense2==2.59.2.11152) ;;
        --parquet) extra+=(pyarrow==19.0.1) ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

python_bin="${PYTHON_BIN:-python3.11}"
command -v git >/dev/null
command -v tar >/dev/null
if ! "$python_bin" -c 'import platform, sys; sys.exit(not (sys.platform == "linux" and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 11)))'; then
    echo "Use Linux x86_64 with Python 3.11 and venv support. Set PYTHON_BIN if needed." >&2
    exit 2
fi

git submodule update --init -- vendor/HexaShell
if [[ ! -x .venv/bin/python ]]; then
    "$python_bin" -m venv .venv
fi
python="$PWD/.venv/bin/python"
"$python" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 11) else "The existing .venv needs Python 3.11.")'

requirements=(-r requirements.txt)
if (( dex )); then
    requirements+=(-r requirements-dex.txt)
fi
"$python" -m pip install --only-binary=:all: "${requirements[@]}" "${extra[@]}"
"$python" -m pip check
out="runs/deploy-$(date -u +%Y%m%dT%H%M%SZ)-$$"
"$python" agent.py smoke --out "$out/smoke"

if (( dex )); then
    pin=39f7c25018f674232ffcf385a61b89a116fde02d
    if [[ -z "${DEXJOCO_X_ROOT:-}" ]]; then
        export DEXJOCO_X_ROOT="$PWD/local/dexjoco-x"
        if [[ ! -e "$DEXJOCO_X_ROOT" ]]; then
            mkdir -p "$(dirname "$DEXJOCO_X_ROOT")"
            git clone --no-checkout https://github.com/dexjoco-x/DexJoCo-X-public.git "$DEXJOCO_X_ROOT"
            git -C "$DEXJOCO_X_ROOT" checkout --detach "$pin"
        fi
    fi
    if [[ "$(git -C "$DEXJOCO_X_ROOT" rev-parse HEAD)" != "$pin" ]] ||
       [[ ! -f "$DEXJOCO_X_ROOT/evaluation/runtime.py" ]] ||
       ! git -C "$DEXJOCO_X_ROOT" diff --quiet HEAD --; then
        echo "DEXJOCO_X_ROOT must be an unmodified DexJoCo-X checkout at $pin." >&2
        exit 2
    fi
    export MUJOCO_GL="${MUJOCO_GL:-osmesa}"
    export PYOPENGL_PLATFORM="${PYOPENGL_PLATFORM:-$MUJOCO_GL}"
    export OPENBLAS_NUM_THREADS=1
    export CUDA_VISIBLE_DEVICES=
    if [[ "$MUJOCO_GL" == osmesa ]]; then
        "$python" -c 'import ctypes; ctypes.CDLL("libOSMesa.so.8")' || {
            echo "Install OSMesa (libosmesa6 on Debian/Ubuntu) before the DexJoCo-X probe." >&2
            exit 2
        }
    fi
    "$python" agent.py dex --out "$out/dex"
fi
echo "Deployment checks passed. Results: $out"
