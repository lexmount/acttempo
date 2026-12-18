#!/bin/sh
# Usage: run-interruptions.sh AUDIO OUTPUT
set -eu
[ "$#" = 2 ] || exit 2
: "${OPENAI_API_KEY:?Set the Freefall provider credential}"
root=$(cd "$(dirname "$0")/.." && pwd)
control="$root/.venv/controller/bin/python"
worker="$root/.venv/worker/bin/python"
"$control" -I "$root/scripts/prepare-interruptions.py" "$1"
env -i HOME="$HOME" PATH=/usr/bin:/bin "$control" -I -m ostone.interruption "$1" "$2" skydive --worker "$worker" &
sky=$!
rc=0
"$control" -I -m ostone.interruption "$1" "$2" freefall --worker "$worker" || rc=$?
wait "$sky" || rc=$?
[ "$rc" = 0 ] || exit "$rc"
"$control" -I -m ostone.action_report "$2" "$2/paired.json"
