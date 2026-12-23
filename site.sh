#!/usr/bin/env bash
# Run from the checkout, with a site-owned controller and ROS setup already active.
set -euo pipefail
cd "$(dirname "$0")"
: "${TOP_CAMERA:?set TOP_CAMERA to a camera index or rs:SERIAL}"
: "${ROS_PYTHON:?set ROS_PYTHON to the ROS 2 interpreter}"
mode="${MODE:-guided}"
case "$mode" in guided|operator) ;; *) echo "expected guided or operator" >&2; exit 2 ;; esac
out="runs/$(date -u +%Y%m%dT%H%M%SZ)-$$"
args=(--out "$out" --side "${SIDE:-right}" --item "${ITEM:-water}"
      --camera "top=$TOP_CAMERA" --ros-python "$ROS_PYTHON")
if [[ -n "${LEFT_CAMERA:-}" ]]; then args+=(--camera "left=$LEFT_CAMERA"); fi
if [[ -n "${RIGHT_CAMERA:-}" ]]; then args+=(--camera "right=$RIGHT_CAMERA"); fi
if [[ -n "${HAND_MAP:-}" ]]; then args+=(--mapping "$HAND_MAP"); fi
if [[ -n "${REFERENCE:-}" ]]; then args+=(--reference "$REFERENCE"); fi
if [[ -n "${HAND_TOPIC:-}" ]]; then args+=(--hand-topic "$HAND_TOPIC"); fi
if [[ -n "${ARM_TOPIC:-}" ]]; then args+=(--arm-topic "$ARM_TOPIC"); fi
if [[ "${LOCAL_VISION:-0}" = 1 ]]; then args+=(--vision); fi
if [[ "${TEACH_C:-0}" = 1 ]]; then
  args+=(--poses "${PALM_TOPIC:?}" "${OBJECT_TOPIC:?}" "${COMMAND_TOPIC:?}" "${WORLD_FRAME:?}"
         --calibration "${CALIBRATION_ID:?}")
else
  echo "Observation only. No object-relative skill without TEACH_C=1."
fi
echo "Local recording: $out"
exec python agent.py "$mode" "${args[@]}"
