#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "$0")" && pwd)"
python="$root/.venv/bin/python"
if [[ ! -x "$python" ]]; then
    echo "Install this checkout first with bash deploy.sh (use --dex for simulation)." >&2
    exit 2
fi
exec "$python" "$root/agent.py" "$@"
