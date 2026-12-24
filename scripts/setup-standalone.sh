#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
for env in .venv/controller .venv/worker; do
    if [ ! -x "$env/bin/python" ]; then
        uv venv --python 3.13 "$env"
    fi
done
uv pip install --python .venv/controller/bin/python -r workflow.txt pyarrow==26.0.1 .
# Freefall pins Pillow 13. Webstone's report dependencies belong to the controller.
worker=.venv/worker/bin/python
uv pip install --python "$worker" -r playback.txt
uv pip install --python "$worker" --no-deps .
"$worker" -I -c 'import freefall, livestage.worker, livestage.osworld, PIL, playwright'
.venv/controller/bin/python -I scripts/check-standalone.py
