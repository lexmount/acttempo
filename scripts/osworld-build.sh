#!/bin/bash
set -eu
base=$(cd "$(dirname "$0")/.." && pwd)
out=${1:?provide a private build directory}
mkdir -p "$out"
# Preserve the source hashes of the earlier macOSWorld release.
sed -e 's/remote Mac shown/remote Ubuntu desktop shown/' -e "/^switch CommandLine.arguments/r $base/scripts/osworld-state.swift" "$base/livestage/Launcher.swift" > "$out/Launcher.swift"
grep -q 'remote Ubuntu desktop shown' "$out/Launcher.swift"
swiftc "$out/Launcher.swift" -o "$out/launcher"
# Reuse the pinned desktop executor with the Ubuntu prompt and OSWorld budget.
sed -e 's/embedded remote Mac/embedded remote Ubuntu desktop/' \
    -e 's/last = history\[-1\] if history else ""/last = next((line for line in reversed(history) if " (denied: " in line), "")/' \
    -e 's/async def free(page, request):/async def free(page, request, *, confirm=None, observe=None):/' \
    -e '/^    async def frame():$/a\
        if observe:\
            await page.evaluate("window.queue")\
            return await observe(page, ring, clock)
' \
    -e 's/gate=SafetyGate(d, live=True)/gate=SafetyGate(d, live=True, confirm=confirm)/' \
    -e 's/max_turns=25, max_seconds=100/max_turns=200, max_seconds=600/' \
    -e 's/max_tokens=4096/max_tokens=16384/' \
    -e 's/+ request), 105/+ request), 605/' \
    "$base/scripts/desktop/remote.py" > "$out/ubuntu_executor.py"
grep -q 'max_turns=200, max_seconds=600' "$out/ubuntu_executor.py"
grep -q 'request), 605' "$out/ubuntu_executor.py"
grep -q 'max_tokens=16384' "$out/ubuntu_executor.py"
grep -q 'SafetyGate(d, live=True, confirm=confirm)' "$out/ubuntu_executor.py"
grep -q 'return await observe(page, ring, clock)' "$out/ubuntu_executor.py"
