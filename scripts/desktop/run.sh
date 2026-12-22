#!/bin/sh
# Arguments: macOSWorld checkout, record directory, SSH wrapper or --offline
set -eu
[ "$#" -ge 3 ] && [ "$#" -le 5 ] || exit 2
product=${5:-both}
case "$product" in both|freefall|skydive) ;; *) exit 2 ;; esac
scripts=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$scripts/../.." && pwd)
worker="$root/.venv/worker/bin/python"
controller="$root/.venv/controller/bin/python"
suite=${4:-navigation}
if [ "$suite" = all ]; then
  unset ACTTEMPO_CASE
  export ACTTEMPO_FRESH=1
  for inventory in "$(dirname "$0")"/*.tsv; do
    name=$(basename "$inventory" .tsv)
    sh "$0" "$1" "$2/$name" "$3" "$name" "$product"
  done
  if [ "$product" = both ]; then
    "$controller" -I "$scripts/coverage.py" "$1" "$2" "$2/coverage.csv" --paired-subset
  fi
  exit 0
fi
case "$suite" in navigation|settings|chess|reminders|contacts|notes|music|editor|dock|calculator|notebooks|finder|quicktime|transfers|dialogs|lookup|assets|cold|authoring|sharing|web|feeds|handoff|signin|workspace) ;; *) exit 2 ;; esac
checkout=$1
output=$2
case "$suite" in cold|authoring|sharing|web|feeds|handoff|signin|workspace) disposable=1 ;; *) disposable=${ACTTEMPO_FRESH:-0} ;; esac
if [ "$disposable" = 1 ] && [ "$3" != --offline ] && [ -z "${ACTTEMPO_CASE:-}" ]; then
  for entrant in freefall skydive; do
    if [ "$product" != both ] && [ "$product" != "$entrant" ]; then continue; fi
    while read -r path digest; do
      id=$(basename "$path" .json)
      if [ -f "$output/$entrant/$id.json" ]; then continue; fi
      mode=
      case "$suite" in web|feeds|handoff) mode=--"$suite" ;; esac
      case "$suite/$id" in workspace/beec16*|workspace/dd6491*) mode=--handoff ;; esac
      ACTTEMPO_CASE=$id "$controller" -I "$scripts/fresh.py" $mode "${ACTTEMPO_TART:?Set ACTTEMPO_TART}" \
        "${TART_HOME:?Set TART_HOME}" "${ACTTEMPO_BASE:-acttempo-sequoia}" "$3" \
        sh "$0" "$checkout" "$output" "$3" "$suite" "$entrant" </dev/null
    done <"$scripts/$suite.tsv"
  done
  exec sh "$0" "$checkout" "$output" --offline "$suite" "$product"
fi
if [ "$3" != --offline ] && [ "$product" = skydive ] && [ "$disposable" = 1 ] && [ "${ACTTEMPO_FOREGROUND:-}" != 1 ] && [ "${ACTTEMPO_GUEST_IP:-}" != 127.0.0.1 ]; then
  unset OPENAI_API_KEY
  exec "$controller" -I "$scripts/controller.py" "$checkout" "$output" "$suite"
fi
if [ "$3" = --offline ]; then
  set -- --offline
else
  if [ "$product" != skydive ]; then
    : "${OPENAI_API_KEY:?Set the Freefall provider credential}"
  fi
  set -- --ssh "$3"
  if [ "$disposable" = 1 ]; then set -- "$@" --case "${ACTTEMPO_CASE:?}"; fi
fi
# Reuse only the exact adapter builds accepted by the paired report.
prior_profiles() {
  "$controller" -I -c '
from acttempo.desktop_report import suite_info
import sys
profiles = suite_info(sys.argv[1] + "-1")[1][sys.argv[2]]
for digest in sorted(profiles):
    print("--prior-profile", digest)
' "$suite" "$1"
}
if [ "$product" != skydive ]; then
  profiles=$(prior_profiles freefall)
  "$worker" -I "$scripts/remote.py" "$checkout" "$output" freefall --suite "$suite" "$@" $profiles
  [ "$product" != freefall ] || exit 0
fi
unset OPENAI_API_KEY
profiles=$(prior_profiles skydive)
helper=$HOME/.ssh/acttempo-screen-auth
if [ "$suite" = signin ] && [ -n "${ACTTEMPO_SCREEN_HELPER:-}" ]; then
  helper=$ACTTEMPO_SCREEN_HELPER
fi
env -i HOME="$HOME" PATH=/usr/bin:/bin ACTTEMPO_FOREGROUND="${ACTTEMPO_FOREGROUND:-}" \
  ACTTEMPO_GUEST_IP="${ACTTEMPO_GUEST_IP:-}" ACTTEMPO_SCREEN_HELPER="$helper" \
  "$worker" -I "$scripts/remote.py" "$checkout" "$output" skydive --suite "$suite" "$@" $profiles
[ "$product" = both ] || exit 0
"$controller" -I -m acttempo.desktop_report "$output" "$output/paired.json" --inventory "$scripts/$suite.tsv"
