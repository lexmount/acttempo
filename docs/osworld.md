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
`playback.txt` with gpt-6-luna.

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
