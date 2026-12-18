#!/bin/sh
# Arguments: macOSWorld checkout, record directory, SSH wrapper or --offline
set -eu
[ "$#" -eq 3 ] || exit 2
scripts=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$scripts/../.." && pwd)
worker="$root/.venv/worker/bin/python"
controller="$root/.venv/controller/bin/python"
checkout=$1
output=$2
if [ "$3" = --offline ]; then
  set -- --offline
else
  : "${OPENAI_API_KEY:?Set the Freefall provider credential}"
  set -- --ssh "$3"
fi
# Earlier Freefall captures predate scroll and function-key support.
"$worker" -I "$scripts/remote.py" "$checkout" "$output" freefall "$@" \
  --prior-profile 5a1e192f218a37b3a4b8bb8589edc5e8c7ed745cde7e06609cdc396bb9e82c73 \
  --prior-profile 1def2e27bb9d19b1c7fec48acf6d2dd75ada18879ba838d55cfe6dae1d0b26d1
unset OPENAI_API_KEY
env -i HOME="$HOME" PATH=/usr/bin:/bin "$worker" -I "$scripts/remote.py" "$checkout" "$output" skydive "$@"
"$controller" -I -m ostone.desktop_report "$output" "$output/paired.json" --inventory "$scripts/navigation.tsv"
