#!/bin/sh
# Usage: run-paired.sh CHECKOUT WAV_DIRECTORY OUTPUT MODEL [TASK]
set -eu
[ "$#" -eq 4 ] || [ "$#" -eq 5 ] || exit 2
: "${OPENAI_API_KEY:?Set OPENAI_API_KEY for Freefall}"
base=$(cd "$(dirname "$0")/.." && pwd)
controller="$base/.venv/controller/bin/python"
worker="$base/.venv/worker/bin/python"
checkout=$1
audio=$2
output=$3
model=$4
if [ "$#" -eq 5 ]; then set -- --task "$5"; else set --; fi
run_browser() {
    "$controller" -I -m ostone.browser_live "$checkout" "$output" --worker "$worker" "$@"
}
run_browser --model "$model" "$@"
run_browser --skydive "$@"
run_browser --model "$model" --audio "$audio" "$@"
run_browser --skydive --audio "$audio" "$@"
