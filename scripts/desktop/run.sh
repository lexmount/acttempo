#!/bin/sh
# Arguments: macOSWorld checkout, record directory, SSH wrapper or --offline
set -eu
[ "$#" -eq 3 ] || [ "$#" -eq 4 ] || exit 2
suite=${4:-navigation}
case "$suite" in navigation|settings|chess|reminders|contacts|notes) ;; *) exit 2 ;; esac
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
# Reuse only the exact adapter builds accepted by the paired report.
prior_profiles() {
  "$controller" -I -c '
from ostone.desktop_report import suite_info
import sys
profiles = suite_info(sys.argv[1] + "-1")[1][sys.argv[2]]
for digest in sorted(profiles):
    print("--prior-profile", digest)
' "$suite" "$1"
}
profiles=$(prior_profiles freefall)
"$worker" -I "$scripts/remote.py" "$checkout" "$output" freefall --suite "$suite" "$@" $profiles
unset OPENAI_API_KEY
profiles=$(prior_profiles skydive)
env -i HOME="$HOME" PATH=/usr/bin:/bin "$worker" -I "$scripts/remote.py" "$checkout" "$output" skydive --suite "$suite" "$@" $profiles
"$controller" -I -m ostone.desktop_report "$output" "$output/paired.json" --inventory "$scripts/$suite.tsv"
