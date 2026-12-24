# OSWorld v2.1

LiveStage runs 108 Ubuntu tasks twice, once with Skydive and once with Freefall.
Each product sees the Ubuntu desktop, controls and the task instruction in a browser panel.
Clicks and keystrokes go to a fresh KVM guest. The official evaluator grades the
resulting desktop and can award partial credit. Report the mean score over matched
tasks separately from the fraction of tasks completed in full.

This is a remote desktop evaluation. The extra browser controls, network latency,
shared web services and product confirmation policies affect the result. The
guest has direct internet access without a benchmark proxy. Use a dedicated
test network with no access to sensitive systems. Keep the tasks, assets,
screenshots and logs private.

The runner expands the disposable root partition if less than 5 GiB is free.
Task 064 uses a Git bundle pinned to the required LIBERO commit. Task 082
uses a separate Docker subnet inside the guest to keep the control connection
open. These changes apply only to temporary guests.

## Prepare the two machines

Use the same LiveStage revision on both machines. Install Git, uv, rsync and
curl. Run these commands from the repository. Setup uses
`$HOME/acttempo/osworld-v21` on each machine and checks the upstream revisions.

On an x86-64 Ubuntu host, install the Hugging Face CLI, unzip and Docker with
Compose. The SSH user needs key authentication, a rootless Docker context for
the websites and KVM access through the default context. Run setup before
starting a batch. It builds the sites, verifies the disk, boots a test guest
and checks the desktop and website sessions.

```sh
bash scripts/setup-osworld.sh ubuntu
```

Tasks 026 and 041 use a disposable GitLab instance and a containerized shell
runner. Reserve loopback port 32768 for the web stack and ports 38921 and 38922 for GitLab. The local fixture token expires
after seven days. Keep the gitlab directory private. Use a fresh fixture for
a new evaluation.

## Which Freefall results changed?

The original 108-task run and the first three live recordings used a browser
panel that forwarded clicks but dropped direct keyboard input aimed at the
desktop image. The panel’s own buttons and text box still worked. Of the 75
trials with confirmation logs, 40 approved at least one keystroke or text
entry. In 37 of those 40 the guest received neither. The remaining 33 trials
lack confirmation logs. The original Freefall score includes this limitation.

The revised table replaces 52 Freefall trials. It keeps all 108 Skydive
scores and 56 Freefall scores. The public JSON marks each replacement with
`input_mode: live-guest-v1`. Each task keeps one score, even if it fell.

* All 40 trials with approved keyboard actions qualified. The other three
  (019, 030 and 057) received some panel input but lost direct keystrokes.
* Of the 33 without confirmation logs, three opened on a blank screen
  (003, 049, 063). Five reached the message limit without typing on editing
  tasks (012, 037, 059, 064, 078). Two showed long stretches without input
  (062, 104). Trial 002 repeated the same click during account setup.
  Screens and actions gave no comparable reason to replace the other 22.
* Two follow-up trials logged eight decision errors each. Task 051 already
  qualified. Task 020 adds one case. We kept the corrected run of 044.

Freefall's mean rose from 0.22 to 1.23 out of 100. It received partial
credit on ten tasks and full credit on none. All 806 confirmation requests
in the 52 replacements were approved. The planning service declined one
prompt (094) after ten approved operations. Decision logs cover 51 replacements.
They show five failed checks, including one on 020 and none on 051.
The first corrected trial of 044 has no decision counters.

The [first live recordings](osworld-live-samples.json) show the old input path.
The replacements combine live video, repaired input and OpenAI Decisions.
Their score change cannot measure the effect of any one setting in isolation.

From 0.5.1, Freefall sends approved shortcuts and text through the same queue
as clicks. Short, printable ASCII input goes through keyboard events to avoid
pasting clips in video editors. Text containing `<`, longer input and
multilingual text use the guest clipboard. An unmapped key gives the planner
feedback to try another control. A safety refusal still stops the agent. The guest accepts only supported keys. It holds modifiers
during clicks and drags, then releases them. Scroll distance scales with the
desktop image and rounds to whole wheel ticks, up to 20 ticks per axis. The panel text box still
handles questions for the simulated user. Each private Freefall trace includes
`executor.jsonl`. For each command it records the guest action count before
local playback, the verb, an error flag and the count after input forwarding.
A rejected shortcut can include its key names. Check `steps.json` for the
actions the guest acknowledged and the video for their effect on the app.

Use a fresh private directory for a new comparison. Resume keeps completed
trials, including those from earlier versions. Keep their scores separate.

## Mac controller

Use a dedicated logged-in Mac with Chrome, Swift, Accessibility and screen
recording permissions. Sign into ChatGPT and leave its English composer idle
with voice off. Skydive uses the foreground. Freefall runs headless with its
native safety gate. The reference run uses OSWORLD_CONFIRM_GUEST=1 to approve
Freefall confirmation requests in the isolated Ubuntu panel. It cannot grant
macOS permissions or override a refusal. Omit the variable to leave requests
unanswered. When resuming with approval enabled, the runner replaces earlier
unconfirmed or ambiguous gate stops only after grading the new trial. Both
traces stay on disk.

Request access to both the [tasks](https://huggingface.co/datasets/xlangai/osworld_v2_tasks)
and [assets](https://huggingface.co/datasets/xlangai/osworld_v2_assets_gated).
Set HF_TOKEN and OPENAI_API_KEY in the shell. The controller uses the API for
Freefall and for tasks that require a model judge or simulated user. Run from
the LiveStage repository, replacing HOST with the SSH destination.

```sh
bash scripts/setup-osworld.sh mac
export LIVESTAGE_FOREGROUND=1
export OSWORLD_CONFIRM_GUEST=1
root="$HOME/acttempo/osworld-v21"
bash scripts/run-osworld.sh "$root/v21" "$root/v21-web" "$root/private" HOST 052
bash scripts/run-osworld.sh "$root/v21" "$root/v21-web" "$root/private" HOST
```

### Live display and private recordings

The published 108-task run used a screenshot after each command. To run a
small comparison with continuous screen updates, install FFmpeg with libx264
on the Mac. Use the same setup and environment variables as above. Set
`OSWORLD_FFMPEG` if the executable is outside PATH. Supply task IDs explicitly.

```sh
OSWORLD_LIVE=1 bash scripts/run-osworld.sh "$root/v21" "$root/v21-web" "$root/private" HOST 044 020 051
open "$root/private/comparison.html"
```

The VM sends JPEG frames through OSWorld's WebSocket at a target of 10 fps.
SSH carries the frames and command replies. Screen updates continue while the
agent waits. The recorder encodes the displayed guest feed as H.264 using
arrival times. It excludes the Mac desktop, microphone and browser controls.
Task 050 disables recording. The runner rejects it in live mode.
The [pilot manifest](osworld-live-samples.json) lists task and video hashes for
the three pairs above. Keep the recordings on the authorized test machines.

[Skydive](https://openai.com/index/meet-skydive/) sees the browser on the Mac.
Freefall samples its isolated page continuously and after commands. Its native
capturer checks for changes at a target of 4 fps and keeps a heartbeat frame
on a static screen. The trial records the number of samples and retained frames.
Neither count measures how often the model receives frames. The browser controls,
network delay and time budget remain part of the measurement. OpenAI has not
published enough settings to establish an exact match to its OSWorld run.

Live results go under `private/live-runs`. Keep the entire folder private.
Live mode makes one attempt per missing trial. A failed recording cannot supply
a score. Resume with the same IDs to skip verified trials.
Rebuild the local player without launching either agent:

```sh
livestage osworld-compare "$root/private" 044 020 051 --baseline ../livestage-site/results/osworld-v21.json
```

The optional baseline adds prior scores, action counts and times. The player aligns the
two recordings at agent handoff for each phase. A shorter clip holds its last
frame. If the grader ended one run at a phase boundary, only the agent that
advanced has a video for the next phase. The scores apply to the entire task.

### Screenshot runs

The first run with a task ID fetches and verifies the complete release
before running that pair. The full run reuses intact results. Each phase allows
up to 200 steps and about ten minutes. Skydive can select Finish at any time.
After an action, the runner also checks whether the active session has ended.
If the composer returns to idle for 15 seconds with no further actions, the
runner records a stopped session and grades the desktop. A pause between
actions alone never ends the task. Freefall requests up to 16,384 output
tokens per turn. A refusal, unanswered confirmation or provider output limit
ends the attempt and the grader checks the desktop. A broken connection or
failed setup leaves the trial open for retry. The scheduler retries interrupted
trials once after the first pass.

Two agents can run at once. Skydive controls the foreground Chrome window.
Freefall sends input to a separate headless page. Tasks that share a website, task
ID or GitLab instance take turns. With at least 16 GiB of available host memory, a third guest can boot
while both agents work. For reviewed local tasks such as the Darktable task,
it can install applications before the agent arrives. Web tasks wait for
the previous desktop to be released before opening a site. Once the last phase releases the foreground window, the next task can
start while the grader checks the previous desktop. Shared websites stay
locked until grading finishes.

The smoke test checks concurrent writes in fresh MailHub, Calendar and
StreamView sessions. It resets one session and verifies that the other
retains its data. After a host reboot, check that the rootless Docker service,
the Compose project and GitLab are running before resuming the batch.

Inspect `private/runs/PRODUCT/ID/result.json` for the score, stop reason,
elapsed seconds and trace directory. The trace contains the initial screen,
actions and subsequent frames. Preserve this directory when resuming.
Model versions, live sites and sampling can change outcomes across runs.

Run `.venv/worker/bin/python -I scripts/osworld-progress.py "$root/private"`
from the repository to verify evidence, list missing IDs and compute both means on
the same tasks. Add `--require-complete` to reject a partial run before publication.
The reference setup uses Skydive build 1002633 and the Freefall revision in
`playback.txt` with gpt-6-luna for planning. This is a text-driven run of
Freefall’s Python agent in a browser panel. The desktop app’s accessibility
tree and voice input are unavailable. The planner, 200-turn limit, ten-minute
budget and token limit differ from the [upstream defaults](https://github.com/walidboulanouar/freefall/blob/9f629e494186bab87a19731037c3d03981a15d91/src/freefall/config.py).

The original adapter used Freefall’s [offline decision rule](https://github.com/walidboulanouar/freefall/blob/9f629e494186bab87a19731037c3d03981a15d91/src/freefall/decide/local.py).
It always returns 0.1 for `needs_replan`, below the 0.6 threshold that interrupts
a turn after an unexpected screen change. Version 0.5.1 uses the upstream
OpenAI Decisions client for those checks and risk decisions. It sends task
context and screen images to OpenAI using the same key as the planner.

The private result records the configured decision service. The `decisions`
field counts completion checks, screen-change checks, requests to replan and
decision errors when available. A transport failure before any planner output
allows up to two retries within the same time budget. The runner never replays
a request that has already produced output.

For a decision check, the upstream [eight-second deadline](https://github.com/walidboulanouar/freefall/blob/9f629e494186bab87a19731037c3d03981a15d91/src/freefall/brain/loop.py#L575-L587)
covers both attempts. From 0.5.2 a stalled first request can retry once
after 4.5 seconds. Retrying a check never repeats a desktop action. The
brain can cancel a check when the screen changes. Only `decision_error`
counts as a failed check. Earlier logs saved counts without exception types.

## Review and export

A full run writes `review.json` and `osworld-v21.json` in the private directory.
Review flags identify cases worth inspecting, including installation warnings
and reported completions that received partial credit. A flag has no effect
on the score or retry queue. Keep the original evidence when investigating a
failure. The export contains scores, timings, versions and stop reasons. It
omits the task instructions, screenshots and typed text.

To repeat the checks offline with the installed worker, run

```sh
export OSWORLD_CONFIRM_GUEST=1
root="$HOME/acttempo/osworld-v21/private"
.venv/worker/bin/python -I scripts/osworld-progress.py "$root" --review --require-complete
.venv/worker/bin/python -I -m livestage.osworld_results "$root"
```
