#!/usr/bin/env bash
# Run from the checkout, with a site-owned controller and ROS setup already active.
set -euo pipefail
cd "$(dirname "$0")"
mode="${1:-${MODE:-guided}}"
case "$mode" in
  check) mode=site-check ;;
  guided|operator) ;;
  *) echo "Usage: bash site.sh [check|guided|operator]" >&2; exit 2 ;;
esac
python="${AGENT_PYTHON:-.venv/bin/python}"
# Keep compatibility with callers who activate a manually installed environment.
if [[ ! -x "$python" && -z "${AGENT_PYTHON:-}" ]]; then python=python; fi
out="${SITE_OUT:-runs/$(date -u +%Y%m%dT%H%M%SZ)-$$}"
args=(--out "$out" --side "${SIDE:-right}" --item "${ITEM:-water}"
      --ros-python "${ROS_PYTHON:-/usr/bin/python3}")
if [[ -z "${TOP_CAMERA:-}${LEFT_CAMERA:-}${RIGHT_CAMERA:-}" ]]; then
  echo "Set TOP_CAMERA, LEFT_CAMERA or RIGHT_CAMERA to a device index or rs:SERIAL." >&2
  exit 2
fi
if [[ -n "${TOP_CAMERA:-}" ]]; then args+=(--camera "top=$TOP_CAMERA"); fi
if [[ -n "${LEFT_CAMERA:-}" ]]; then args+=(--camera "left=$LEFT_CAMERA"); fi
if [[ -n "${RIGHT_CAMERA:-}" ]]; then args+=(--camera "right=$RIGHT_CAMERA"); fi
if [[ -n "${HAND_MAP:-}" ]]; then args+=(--mapping "$HAND_MAP"); fi
if [[ -n "${ARM_MAP:-}" ]]; then args+=(--arm-mapping "$ARM_MAP"); fi
if [[ "$mode" != site-check && -n "${REFERENCE:-}" ]]; then args+=(--reference "$REFERENCE"); fi
if [[ -n "${HAND_TOPIC:-}" ]]; then args+=(--hand-topic "$HAND_TOPIC"); fi
if [[ -n "${ARM_TOPIC:-}" ]]; then args+=(--arm-topic "$ARM_TOPIC"); fi
if [[ "$mode" == operator && "${LOCAL_VISION:-0}" = 1 ]]; then args+=(--vision); fi
if [[ "${TEACH_C:-0}" = 1 ]]; then
  args+=(--poses "${PALM_TOPIC:?}" "${OBJECT_TOPIC:?}" "${COMMAND_TOPIC:?}" "${WORLD_FRAME:?}"
         --calibration "${CALIBRATION_ID:?}")
else
  echo "Observation only. No object-relative skill without TEACH_C=1."
fi
echo "Local recording: $out"
exec "$python" agent.py "$mode" "${args[@]}"
