#!/bin/sh
set -eu
[ "$#" = 2 ] || exit 2
: "${OPENAI_API_KEY:?Set the Freefall provider credential}"
root=$(cd "$(dirname "$0")/.." && pwd)
exec "$root/.venv/controller/bin/python" -I "$root/scripts/paired-interruptions.py" "$1" "$2"
