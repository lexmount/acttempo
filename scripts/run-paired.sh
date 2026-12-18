#!/bin/sh
# Usage: run-paired.sh CHECKOUT WAV_DIRECTORY OUTPUT MODEL [TASK]
set -eu
[ "$#" -eq 4 ] || [ "$#" -eq 5 ] || exit 2
base=$(cd "$(dirname "$0")/.." && pwd)
controller="$base/.venv/controller/bin/python"
worker="$base/.venv/worker/bin/python"
checkout=$1
audio=$2
output=$3
model=$4
if [ "$#" -eq 5 ]; then set -- --task "$5"; else set --; fi
exec "$controller" -I "$base/scripts/run-independent.py" "$checkout" "$audio" "$output" "$model" --worker "$worker" "$@"
