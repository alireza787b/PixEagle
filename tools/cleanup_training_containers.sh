#!/usr/bin/env bash
# Idempotent teardown for the isolated Gazebo/SIH training stack.
#
# A crashed or background-killed launcher cannot run its own "Ctrl+C" cleanup,
# which is how leaked Gazebo/PX4 containers accumulate and starve the host
# (they appear in `ps` as "ruby" because Gazebo Harmonic's CLI is Ruby-based).
# Run this before (re)launching a training profile to guarantee a clean host.
set -euo pipefail

MATCH="pixeagle-training"
names="$(docker ps -aq --filter "name=${MATCH}" 2>/dev/null || true)"

if [ -n "${names}" ]; then
    count="$(printf '%s\n' "${names}" | sed '/^$/d' | wc -l)"
    printf '%s\n' "${names}" | xargs -r docker rm -f >/dev/null
    echo "Removed ${count} leaked ${MATCH} container(s)."
else
    echo "No leaked ${MATCH} containers."
fi

# Best-effort: stray host-side gRPC servers from a prior run (only when no
# PixEagle backend container is currently using them).
if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -q "${MATCH}-backend"; then
    pkill -x mavsdk_server_bin 2>/dev/null && echo "Stopped stray mavsdk_server_bin." || true
fi