#!/bin/sh
# Arguments: macOSWorld checkout, record directory, SSH wrapper or --offline
set -eu
[ "$#" -eq 3 ] || [ "$#" -eq 4 ] || exit 2
suite=${4:-navigation}
case "$suite" in navigation|settings) ;; *) exit 2 ;; esac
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
# Retain verified captures from earlier adapters.
"$worker" -I "$scripts/remote.py" "$checkout" "$output" freefall --suite "$suite" "$@" \
  --prior-profile 8b9dfcf827224e6cbf120608ff1831c2264e170b427da3af1a28a2f768eb6526 \
  --prior-profile 057fbba0f885693e2795e2126c5465943983ab500fb1ea985cc320a41fcf0f08 \
  --prior-profile 1229768862d4f1b07a4a2cc55407662f3a8b75fd708aaad9d18ff41c36c18154 \
  --prior-profile 3dd32ede02759633670caa8c8eb0e588e5d8da9b0880987f11a281e8fe3cc9f3 \
  --prior-profile 5a1e192f218a37b3a4b8bb8589edc5e8c7ed745cde7e06609cdc396bb9e82c73 \
  --prior-profile 1def2e27bb9d19b1c7fec48acf6d2dd75ada18879ba838d55cfe6dae1d0b26d1
unset OPENAI_API_KEY
env -i HOME="$HOME" PATH=/usr/bin:/bin "$worker" -I "$scripts/remote.py" "$checkout" "$output" skydive --suite "$suite" "$@" \
  --prior-profile 7d7f26e297f1ac3ca873a5899bfd21e254027bf0ef39fa1a41f945c8c461bf63 \
  --prior-profile ef4610d6c34c5fd345fa61c65e0d7abc8ba6613a94c1f092a665dc6daa76b76c
"$controller" -I -m ostone.desktop_report "$output" "$output/paired.json" --inventory "$scripts/$suite.tsv"
