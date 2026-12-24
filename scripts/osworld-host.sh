#!/bin/bash
set -eu
umask 077
export DOCKER_CONTEXT=rootless
export OSWORLD_IMAGE="$PWD/osworld-v2-ubuntu-x86.qcow2"
# Two regular slots. One extra standby can boot on hosts with spare memory.
[[ "$1" =~ ^[0-9]{3}$ ]] || exit 2
key=$1
if [[ "$key" == 026 || "$key" == 041 ]]; then key=gitlab; fi
exec 8>".fixture-$key.lock"
flock -w 3000 8 || exit 75
exec 9>.guest-1.lock
exec 7>.guest-2.lock
exec 6>.guest-standby.lock
standby_slot() {
  [[ "${OSWORLD_STANDBY:-0}" == 1 ]] &&
    awk '/^MemAvailable:/ {ok=($2 >= 16777216)} END {exit !ok}' /proc/meminfo &&
    flock -n 6
}
for attempt in {1..1500}; do
  if flock -n 9 || flock -n 7 || standby_slot; then
    exec timeout -s INT -k 30s 90m v21/.venv/bin/python -u osworld-guest.py "$1"
  fi
  sleep 2
done
exit 75
