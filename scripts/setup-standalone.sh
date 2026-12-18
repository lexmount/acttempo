#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
for env in .venv/controller .venv/worker; do
    if [ ! -x "$env/bin/python" ]; then
        uv venv --python 3.13 "$env"
    fi
done
uv pip install --python .venv/controller/bin/python -r workflow.txt pyarrow==26.0.1 .
uv pip install --python .venv/worker/bin/python -r playback.txt .
.venv/controller/bin/python -I scripts/check-standalone.py
