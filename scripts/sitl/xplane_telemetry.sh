#!/usr/bin/env bash
# One foreground terminal for the local ALIA lab. No system profiles or PX4 startup.
set -euo pipefail

usage() {
    echo 'Usage: bash scripts/sitl/xplane_telemetry.sh --check | --simulation-only'
    echo 'Disconnect aircraft and radios. Use one isolated simulator and no other vehicle links.'
}

case "${1:-}" in
    --help|-h) usage; exit 0 ;;
    --check|--simulation-only) [[ $# == 1 ]] || { usage; exit 2; } ;;
    *) usage; exit 2 ;;
esac

fail() { echo "PixEagle: $*" >&2; exit 1; }
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"
[[ $(uname -s) == Linux ]] || fail 'Open a Linux or Ubuntu WSL terminal.'
for tool in python3 ss sha256sum mavlink-routerd; do
    command -v "$tool" >/dev/null || fail "Missing $tool. See docs/WINDOWS_SITL_XPLANE.md."
done
if compgen -G '/dev/ttyACM*' >/dev/null || compgen -G '/dev/ttyUSB*' >/dev/null; then
    fail 'Serial device detected. Disconnect hardware before running this simulation lab.'
fi

case "$(uname -m)" in
    x86_64) arch=X86_64 ;;
    aarch64|arm64) arch=ARM64 ;;
    *) fail 'Use an x86_64 or ARM64 Linux lab.' ;;
esac
# shellcheck source=../setup/binary-manifest.env
source scripts/setup/binary-manifest.env
key="PIXEAGLE_BINARY_MAVLINK2REST_SHA256_LINUX_$arch"
if [[ ! -x bin/mavlink2rest ]] ||
    ! printf '%s  bin/mavlink2rest\n' "${!key}" | sha256sum --check --status; then
    fail 'Missing or unverified MAVLink2REST. Run make download-binaries while stopped.'
fi

sockets=$(ss -H -lntu) || fail 'Cannot check local listeners.'
if grep -E ':(12550|14540|14550|14569|15760|8088|50051)[[:space:]]' <<< "$sockets" >&2; then
    fail 'Port in use. Check the owner with ss -lntup. Do not start a second route.'
fi
echo 'Telemetry prerequisites and ports checked.'
[[ $1 == --simulation-only ]] || exit 0

umask 077
lab=$(mktemp -d)
cleanup() {
    trap - INT TERM HUP
    # Ask Bash only for the live jobs of this non-interactive script.
    local pid
    for pid in $(jobs -pr); do
        kill -TERM "$pid" 2>/dev/null || true
    done
    wait || true
    rm -f -- "$lab/router.conf"
    rmdir -- "$lab/empty" "$lab" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 0' INT TERM HUP
mkdir "$lab/empty"
printf '[General]\nTcpServerPort = 0\nReportStats = false\n' > "$lab/router.conf"
python3 scripts/sitl/qgc_monitor.py &
./bin/mavlink2rest -c udpin:127.0.0.1:14569 -s 127.0.0.1:8088 &
mavlink-routerd -c "$lab/router.conf" -d "$lab/empty" -t 0 \
    -e 127.0.0.1:14540 -e 127.0.0.1:14569 -e 127.0.0.1:12550 127.0.0.1:14550 &

for _ in {1..50}; do
    sockets=$(ss -H -lntu)
    ready=true
    for port in 12550 14550 14569 15760 8088; do
        if ! grep -Fq "127.0.0.1:$port " <<< "$sockets"; then ready=false; break; fi
    done
    if [[ $ready == true ]]; then
        echo 'Local route listening. Start PX4 next. QGC monitor on TCP 15760. Ctrl+C stops these helpers.'
        wait -n || true
        fail 'A telemetry helper exited. Check the messages above before restarting.'
    fi
    sleep 0.1
done
fail 'Local telemetry did not start. Check the addresses and ports above.'
