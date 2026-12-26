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
    -e 's/from freefall.decide.local import LocalDecider/from freefall.decide.openai_decisions import OpenAIDecisions/' \
    -e '/from freefall.providers.openai_responses import OpenAIResponses/a\
    from livestage.osworld_live import osworld_brain, osworld_planner, osworld_decider
' \
    -e 's/brain = Brain(/brain = osworld_brain(Brain)(/' \
    -e 's/provider=OpenAIResponses(/provider=osworld_planner(OpenAIResponses)(/' \
    -e 's/d = LocalDecider()/d = osworld_decider(OpenAIDecisions, telemetry)()/' \
    -e 's/async def free(page, request):/async def free(page, request, *, relay, confirm=None, observe=None, telemetry=None, tokens=16384, linux=False):/' \
    -e '/^    async def frame():$/a\
        if observe:\
            await page.evaluate("window.queue")\
            return await observe(page, ring, clock)
' \
    -e '/^            for e in result.events:$/i\
            if await relay(result, self.held.keys):\
                await frame()\
                return result
' \
    -e 's/clock=clock,/clock=clock, telemetry=telemetry,/' \
    -e '/^    d = osworld_decider/i\
    target = {"platform": "linux"} if linux else {}
' \
    -e 's/gate=SafetyGate(d, live=True)/gate=SafetyGate(d, live=True, confirm=confirm, **target)/' \
    -e 's/max_turns=25, max_seconds=100/max_turns=200, max_seconds=600/' \
    -e 's/max_tokens=4096/max_tokens=tokens, **target/' \
    -e 's/+ request), 105/+ request), 605/' \
    "$base/scripts/desktop/remote.py" > "$out/ubuntu_executor.py"
grep -q 'max_turns=200, max_seconds=600' "$out/ubuntu_executor.py"
grep -q 'request), 605' "$out/ubuntu_executor.py"
grep -q 'max_tokens=tokens' "$out/ubuntu_executor.py"
grep -Fq 'SafetyGate(d, live=True, confirm=confirm, **target)' "$out/ubuntu_executor.py"
grep -q 'return await observe(page, ring, clock)' "$out/ubuntu_executor.py"
grep -q 'await relay(result, self.held.keys)' "$out/ubuntu_executor.py"
grep -q 'd = osworld_decider(OpenAIDecisions, telemetry)()' "$out/ubuntu_executor.py"
