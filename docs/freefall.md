# Freefall 0.3.1 evaluation profiles

Use these commands for a **new cohort**. The published results use earlier builds.
A pilot checks the product path and scoring on a few cases. It does not replace a leaderboard row.

[Freefall's own evaluation](https://github.com/walidboulanouar/freefall/blob/v0.3.1/BENCHMARKS.md)
does not identify a winning configuration for these seven tests. We use the
OpenAI onboarding option for both planning and decisions, with GPT-6 Luna
through Responses and Decisions. We leave reasoning and temperature to the
provider. [The release defaults](https://github.com/walidboulanouar/freefall/blob/v0.3.1/src/freefall/config.py)
supply the 600-token limit, fast risk checks, confirmation, risk threshold
of 0.6, GPT-4o mini Transcribe and Gemini Live 1. Duplex is a separate
experiment. A failed provider call must never silently switch models.

## Setup

Use a dedicated Mac with Chrome. Install the controller and a separate Python 3.13
worker in the same checkout. Set OPENAI_API_KEY in the environment and add
GEMINI_API_KEY for voice sessions. Only use inputs cleared for the selected
providers. Keep recordings private. Run one desktop agent at a time.

```sh
uv sync --locked
uv venv --python 3.13 .venv/official
W="$PWD/.venv/official/bin/python"
C="$PWD/.venv/bin/python"
uv pip install --python "$W" -r freefall-031.txt
uv pip install --python "$W" --no-deps .
"$W" -m playwright install ffmpeg
```

Reinstall both packages after a code change. Use the pinned inputs and device
setup in [Running evaluations](running.md). The variables below refer to those
local checkouts, fixture directories and a new private output directory OUT.

## Browser and desktop

Capture runs while the model thinks. The worker targets four samples per second,
keeps significant changes and a two-second heartbeat, and refreshes after actions.
The planner normally sees one frame per turn. A recording at ten frames per
second does not mean the provider receives ten images per second. Check grabs,
kept frames, the longest gap and the action trace together.

```sh
"$W" -I scripts/check-freefall.py "$MINIWOB"
"$C" -I -m livestage.browser_live "$MINIWOB" "$OUT/web" --worker "$W" --official --model gpt-6-luna --task drag-box
"$C" -I -m livestage.browser_live "$MINIWOB" "$OUT/web" --worker "$W" --official --model gpt-6-luna --audio "$WOB_AUDIO" --task click-tab-2-medium
```

The first command uses scripted input without a provider to check the actual
drop target in Chrome. The next two use live inference. MiniWoB++ uses seed 1,
16 turns and 60 seconds. The 450 × 300 viewport renders at 2× without changing
CSS layout. Spoken trials report transcription time separately.

Use a [disposable 1024 × 768 macOSWorld guest](../scripts/desktop/README.md).
This pilot covers logged-in guest input. Run one case per clone. The guest
accepts a limited set of keys and text. Only scoped Calculator confirmations
can proceed automatically. Inspect unsupported operations and declined
confirmations before expanding beyond this pilot.

```sh
"$W" -I scripts/desktop/fresh.py "$TART" "$MACHINES" "$BASE" "$SSH_HELPER" \
  "$W" -I scripts/desktop/remote.py "$MACOSWORLD" "$OUT/mac" freefall \
  --suite calculator --case 12fea1c8-55ec-f895-a1a4-89b79ec7b838 --official --ssh "$SSH_HELPER"
```

macOSWorld allows 25 turns and 100 seconds. A separate guest connection carries
screen frames while keys are being sent. The guest supplies the focused app and
role when available. This is not a full accessibility tree.

Prepare the [OSWorld host, checkout, judge and verified plan](osworld.md).
The Linux host runs the Ubuntu guest and its fixtures. The Mac runs Freefall
with the target OS set to Linux for planning and safety decisions. The agent
sees the 1100 × 800 control panel. The recording shows the 1920 × 1080 guest.

```sh
bash scripts/osworld-build.sh "$OUT/build"
"$W" -I scripts/osworld-client.py "$HOST" "$PLAN" "$OUT/ubuntu" 001 freefall \
  --launcher "$OUT/build/launcher" --checkout "$OSWORLD" --judge-python "$JUDGE" \
  --live "$FFMPEG" --official --confirm-guest
```

OSWorld allows 200 turns and 600 seconds per phase. Use a separate directory
for the controlled budget variant with `--tokens 16384`. Task 050 is excluded
from the recording pilot. Keep the individual scores for both budgets.
Only the isolated panel can receive confirmation. Forced confirmations stay blocked.

## Voice

```sh
LIVE=gemini-live:gemini-live-1
"$C" -I -m livestage.interruption "$CEKURA" "$OUT/cekura" freefall --suite cekura --case NB-21-x1-f-us --route "$LIVE" --worker "$W"
"$C" -I -m livestage.interruption "$FDB" "$OUT/actions" freefall --suite fdb --case synthetic_user_interruption-1 --route "$LIVE" --worker "$W"
"$C" -I -m livestage.playback run user_interruption "$OUT/audio" --ids 1 --worker "$W" --audio "$FDB" --route "$LIVE"
```

For offline grading, pass the same route to `playback score`. The scorer
checks the backend and Freefall revision on every clip. Omitting the route
selects the historical unversioned recordings only.

```sh
"$C" -I -m livestage.playback score user_interruption "$OUT/audio" --ids 1 --route "$LIVE"
```

Use `gemini-duplex:gemini-live-duplex-1` in separate directories for the
Duplex comparison. Both routes consume 24 kHz audio through LiveAgent.
Direct and delegated tasks share the same two-button page. Only single left clicks and waits can change the interaction. Target resolution uses button geometry first, then the configured Gemini 3.5 Flash Lite grounder. The trace counts actual calls.
A trial needs blue activity within 1.5 seconds before the caller speaks.
The playback test has no desktop. It needs a dedicated BlackHole 2ch loopback
on the test Mac. Acoustic stop measures the first 250 ms of sustained silence
after overlap. A verified stop also requires a matching interruption signal.

## Game Bench

Check out [Game Bench](https://github.com/waple0820/skydive-game-bench/tree/41527ffbd3991bb4e8936b626d0ff83b599c741d)
at the linked revision. The launcher checks both file hashes, runs the Chinese
page in isolated Chrome, records video and blocks external page requests.

```sh
"$W" -I scripts/freefall-games.py "$GAME" "$OUT/game" --pilot
"$W" -I scripts/freefall-games.py "$GAME" "$OUT/game-motion" --pilot --animated
```

The pilot samples a minute of play. The upstream runner streams every fourth
painted frame and can start another turn after an error. Check log.jsonl
for output limits, aborted plans, clicks and hits. The animated variant disables
mid-turn replanning on this page only. Risk checks remain enabled. The upstream
game budget of 4096 tokens is available separately with `--tokens 4096`.
Neither pilot produces a 50-game score.

## Pilot evidence

The [recording hashes](freefall-pilot.json) identify private videos for audit.
Game entries in order cover the default, animated and animated 4096-token
variants. All three ended with zero hits in the first game. The default
cancelled 19 of 20 turns to replan. Disabling mid-turn replanning let the
agent click more often, but did not improve the hit count.

Both task 017 recordings used the host platform prompt. The first stopped
at the output limit after two inputs. Allowing 16,384 tokens led to 195 inputs
and a timeout. Both received zero credit. Task 001 used the Linux prompt.
It delivered 12 inputs, including Ctrl+F and text, and received zero credit.
The first attempt on 001 ended without a grade after an empty model reply.
The runner now grades that terminal state and records the reason.
These tasks do not estimate a platform effect or a suite score.
