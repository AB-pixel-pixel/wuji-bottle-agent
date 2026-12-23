#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

usage() {
    echo "Usage: bash deploy.sh [--dex]"
    echo "PYTHON_BIN defaults to python3.11. DEXJOCO_X_ROOT can point to a local pinned checkout."
}

dex=0
for arg in "$@"; do
    case "$arg" in
        --dex) dex=1 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

python_bin="${PYTHON_BIN:-python3.11}"
for tool in git tar flock; do
    if ! command -v "$tool" >/dev/null; then
        echo "Missing system command: $tool" >&2
        exit 2
    fi
done
if ! "$python_bin" -c 'import platform, sys; sys.exit(not (sys.platform == "linux" and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 11)))'; then
    echo "Use Linux x86_64 with Python 3.11 and venv support. Set PYTHON_BIN if needed." >&2
    exit 2
fi
if (( dex )); then
    "$python_bin" -c 'from dex_runtime import activate_renderer; activate_renderer()' || exit 2
fi

mkdir -p local
exec 9>local/deploy.lock
flock -n 9 || {
    echo "Another deployment is using this checkout." >&2
    exit 2
}

git submodule update --init -- vendor/HexaShell
if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    "$python_bin" -m venv .venv || {
        echo "Virtual environment setup failed. Install Python 3.11 with venv and ensurepip support." >&2
        exit 2
    }
fi
python="$PWD/.venv/bin/python"
"$python" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 11) else "The existing .venv needs Python 3.11.")'

requirements=(-r requirements.txt)
if (( dex )); then
    requirements+=(-r requirements-dex.txt)
fi
"$python" -m pip install --only-binary=:all: "${requirements[@]}"
"$python" -m pip check
mkdir -p runs
out="$(mktemp -d "runs/deploy-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX")"
echo "Deployment evidence: $out"
"$python" -m pip freeze > "$out/installed.txt"
bash run.sh smoke --out "$out/smoke"

if (( dex )); then
    if [[ -z "${DEXJOCO_X_ROOT:-}" ]]; then
        export DEXJOCO_X_ROOT="$PWD/local/dexjoco-x"
        if [[ ! -e "$DEXJOCO_X_ROOT" ]]; then
            pin="$("$python" -c 'from dex_runtime import DEX_PIN; print(DEX_PIN)')"
            stage="$(mktemp -d "$PWD/local/.dexjoco-x.XXXXXXXX")"
            trap 'rm -rf -- "$stage"' EXIT
            git clone --no-checkout https://github.com/dexjoco-x/DexJoCo-X-public.git "$stage"
            git -C "$stage" checkout --detach "$pin"
            mv -T -- "$stage" "$DEXJOCO_X_ROOT"
            trap - EXIT
        fi
    fi
    export OPENBLAS_NUM_THREADS=1
    export CUDA_VISIBLE_DEVICES=
    bash run.sh dex --out "$out/dex"
fi
echo "Deployment checks passed. Results: $out"
