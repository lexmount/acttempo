# LiveStage

**Can an agent work and listen at the same time?**

[![CI](https://github.com/lexmount/livestage/actions/workflows/check.yml/badge.svg)](https://github.com/lexmount/livestage/actions/workflows/check.yml)
[![License](https://img.shields.io/badge/code-Apache--2.0-51735b)](LICENSE)
[![Reports](https://img.shields.io/badge/Reports-LiveStage-51735b)](https://livestage.lexmount.io/#overview-title)

LiveStage benchmarks real-time computer-use agents. We test whether they finish tasks, stop when you say “wait” and keep going when you say “mm-hm”.

[Compare Skydive and Freefall](https://livestage.lexmount.io/) on the same tasks. Glide has results for browser tasks. The current studies cover browser tasks and macOS apps. Separate voice tests measure when an agent stops acting and when its speech cuts off.

[Webstone](https://github.com/lexmount/webstone) evaluates browsers and web tools. LiveStage uses its scheduling, evidence and reporting tools for desktop and voice tasks.

[Reproduce results](#reproduce-the-published-comparison) · [Evaluation tracks](TRACKS.md) · [OSWorld v2.1 setup](docs/osworld.md) · [Website](https://livestage.lexmount.io/) · [Website source](https://github.com/lexmount/livestage-site) · [Report generator](livestage/paired.py)

Live desktop and device commands check the Mac model before opening a window or playing audio. By default, run them inside a macOS VM with its own login and audio devices. For Tart, start the provisioned VM with `tart run livestage-tahoe --no-graphics --no-clipboard` and run the commands over SSH. Headless Freefall browser trials and offline scoring can run on the host.

## CLI

Install from a checkout with `python -m pip install .` (Python 3.11+).
The installed command works outside the repository. Run `livestage --help` for
live adapters, input pairing and publication commands. Native runs still need
the worker and device setup documented below.

```sh
livestage tracks
livestage snapshot ../livestage-site/results/fdb-acoustic.json
livestage report ../livestage-site/results/fdb-acoustic.json ./playback
livestage reproduce ../livestage-site ./reports
```

The [study adapters](livestage/studies.py) validate evidence before producing
either a leaderboard snapshot or a bilingual report. Each protocol supplies a
reader, page sections and case details. The shared renderer owns navigation,
Webstone page slots, chart checks, language switches and evidence downloads.
Register a dataset in [editions.json](livestage/editions.json). A desktop task
group needs only [its inventory, profiles and copy](livestage/desktop_suites.json).
Keep measurements in the evidence. Add study-specific observations to
[observations.json](livestage/observations.json) under the exact evidence SHA-256.
Changing the evidence detaches those notes and the matching example video.

## Software releases

Batch changes until an operator needs a new install. Website edits, docs,
tests, CI and new scores alone do not warrant a PyPI release. Deploy the
site independently and give evidence revisions their own identifiers.

| Change for an existing user | Bump |
| --- | --- |
| Existing commands or formats stop working | Major |
| New compatible command, adapter or scoring capability | Minor |
| Fix to existing behavior or installation | Patch |

In the release PR, explain the change at the top of `CHANGELOG.md` under
`## X.Y.Z (minor)` (or `major` or `patch`). Update `pyproject.toml`, run
`uv lock` and commit. Fetch tags and run `python scripts/check_release.py --plan`
on the committed candidate. It compares package files, build settings,
distribution manifests and installation requirements with the latest
software tag. Review the change and bump together. After merge and green checks, tag the reviewed main commit
`vX.Y.Z`. Never move a published tag. The designated PyPI reviewer approves
the upload after the build passes.

The tag workflow reruns Linux and macOS checks, verifies the tag against main,
the project version and the lock, builds both distributions and checks them
with Twine. PyPI Trusted Publishing uses the GitHub repository
`lexmount/livestage`, workflow `publish-pypi.yml` and environment `pypi`.
Only the upload job can request an OIDC token. After PyPI accepts the upload,
a separate job creates the GitHub Release from the existing tag and changelog.
If that step fails, retry the failed job without uploading the package again.

[Website releases](https://github.com/lexmount/livestage-site#releases)
use independent tags in `livestage-site`. A site tag triggers verification
and deployment to Cloudflare Pages. Merging to main alone publishes neither
the website nor the Python package.

## Reproduce the published comparison

With Python 3.13 and uv, run these commands from the LiveStage checkout.
The site repository holds the public trial records. The runner ships the
scoring code and five example recordings. `workflow.txt` pins Webstone. No account, model API or desktop session is needed to rebuild the reports.

```sh
git clone https://github.com/lexmount/livestage-site.git ../livestage-site
uv venv --python 3.13 .venv/controller
uv pip install --python .venv/controller/bin/python -r workflow.txt .
.venv/controller/bin/python -I scripts/reproduce.py ../livestage-site ../reports
```

Open `../reports/summary.json` for counts and `../reports/<study>/en/index.html`
or `zh/index.html` for case details. Choose a new output directory each time.
For the dashboard, run `npm ci && npm run build` in the site checkout with Node 22.13+.
The dashboard links to the public reports on Yours. The copies in
`../reports` open offline.

[Game Bench](https://yours.lexmount.com/artifact-site/s/ALJn_HAWlm4P) is a separate
official Skydive run on 50 games. Run `livestage snapshot ../livestage-site/results/game-bench.json`
to rescore its public details offline. The [Play Games track](https://livestage.lexmount.io/?track=games)
shows the clear rate. The Game Bench score also credits partial progress.
The source gives the date, language and seed but omits the desktop build and raw recordings.

In the paired studies, Skydive and Freefall each have 1,459 trials. Glide has 260, all on MiniWoB++. The desktop study covers 217 of the 231 English
tasks. The audio study uses published acoustic observations and trace hashes.
It measures output detection separately from verified stops. A null stop rate
means no speech was detected. The five videos show separate example runs.

### Recheck Freefall output limits

Freefall 9f629e4 defaults to 600 output tokens per planning turn. The desktop and
MiniWoB++ adapters now request 4,096. The three real-time voice studies use a
separate backend. Their scores did not change.

The updated comparison replaces 58 failed Mac trials and two spoken browser
trials. One Mac task earned full credit before the response was cut short, so
its grade stands. Each updated JSON file keeps the original records in
`prior_600`. To rebuild the earlier reports, check out site commit
`79cf1dd5868d246fcb43b555f9a94c7bacaeb73f` in a separate directory and pass
`--baseline` to `scripts/reproduce.py`.

To rerun just these trials, complete the live setup below, set `OPENAI_API_KEY`
and configure the [Tart guest](scripts/desktop/README.md) with the office apps
and Xcode. Run the commands one at a time from the LiveStage checkout.

```sh
py=.venv/controller/bin/python
"$py" -I scripts/retry-limits.py standalone ../livestage-site ../recheck \
  --checkout ../inputs/miniwob-plusplus --audio ../inputs/wob
"$py" -I scripts/retry-limits.py mac-desktop ../livestage-site ../recheck \
  --checkout ../inputs/macosworld --ssh scripts/desktop/ssh.sh
```

Use a new output directory for a new experiment. Repeat the same command to
resume missing trials. Use `--collect` in place of the checkout and device
options to assemble saved results offline. The runner keeps failures and
verifies the original cohort before producing a comparison.

## Run Game Bench

Use Python 3.13 and Google Chrome. Install the same LiveStage version in both
environments. From this checkout:

```sh
uv sync --locked --python 3.13
uv venv --python 3.13 .venv/worker
uv pip install --python .venv/worker/bin/python playwright==1.66.0 .
.venv/worker/bin/playwright install ffmpeg
.venv/bin/livestage games --check ../game-check
```

The check opens [Game Bench](https://yours.lexmount.com/artifact-site/s/ALJn_HAWlm4P),
checks the revision and rules, and gives up in the first practice game.
It needs no product login and never produces a score.

For Skydive, reserve an isolated Mac with Swift command line tools. Build
1002633 requires macOS 26 or later. Sign in, allow Accessibility and Screen
Recording, and leave the English composer empty with voice off. Close other
apps and disable notifications. On a dedicated physical Mac, set
`LIVESTAGE_FOREGROUND=1` for the native commands. The default requires a macOS VM.

```sh
.venv/bin/livestage games --practice ../game-practice
.venv/bin/livestage games --skydive ../game-session
.venv/bin/livestage snapshot ../game-session/games.json
.venv/bin/livestage report ../game-session/games.json ../game-report
```

Practice stops after one unscored game. The full run uses a fresh Chrome
profile, English instructions, seed 1 and a single continuous session. Keep
the desktop free for up to four hours. Chrome goes offline after loading the
games. Skydive uses the screen, keyboard and mouse. LiveStage records each
final banner, including timeouts and give-ups, then stops the agent without
submitting. Keep the video and session folder private.

Repeat the command with the same folder to verify and score a completed run
without launching the product. Game Bench resets on reload. Keep interrupted
sessions for diagnosis and start a new folder for a fresh attempt. Never
combine sessions or mix this edition with the published Chinese run.

### Prepare a new live run

On the test Mac, install Samantha, Git, curl and the tools listed in the
[desktop setup](scripts/desktop/README.md). Run these commands once.

```sh
sh scripts/setup-standalone.sh
.venv/controller/bin/python -I scripts/prepare-studies.py ../inputs
uv run scripts/desktop/fetch-files.py ../inputs/benchmark_files
.venv/worker/bin/freefall speech-model install whisper:small
```

The downloader checks the pinned MiniWoB++ and macOSWorld checkouts, the
LiveStage speech pack on GitHub Releases and the caller audio from
[Cekura](https://huggingface.co/datasets/cekura/turn-taking-bench) and
[Full-Duplex-Bench](https://huggingface.co/datasets/zhaochenyang20/full-duplex-bench).
It reuses verified files. For macOSWorld, also provision the guest and its
[fixture files](scripts/desktop/README.md) before launching the desktop suites.
The macOS image, product logins and provider keys are supplied by the operator.

Use `../inputs/miniwob-plusplus` and `../inputs/wob` for the browser runner,
`../inputs/macosworld` for desktop, `../inputs/cekura` for Cekura and
`../inputs/fdb` for both Full-Duplex-Bench studies. The commands below describe
each runner. On a reserved Mac, `LIVESTAGE_FOREGROUND=1` lets Skydive use the
host keyboard, screen and virtual microphone. Leave it unset on a shared Mac.
New action runs use Skydive 1002610. The archived Cekura run used 1002552.
Keep new measurements separate. Model updates and timing can change outcomes.

## Record a task example

Each video pairs two fresh, unscored runs. Playwright records the task window. The Mac task shows the remote console the agents operate. The voice-only task shows a live input and output meter. Orange rings mark pointer presses, including presses on disabled controls.

Use headphones. The left channel contains the caller and Skydive app audio from ScreenCaptureKit. The right contains the caller and Freefall’s output buffer, including any interruption that clears the queue. Switching views keeps both channels. The Calculator task is silent. Both videos start with the task prompt or the first remote frame. The shorter recording holds its last frame.

Use the worker from `sh scripts/setup-standalone.sh`, Chrome, Playwright’s FFmpeg helper (`.venv/worker/bin/playwright install ffmpeg`), and a local FFmpeg with H.264 and AAC. Prepare the pinned checkouts and speech inputs described below. Freefall needs its local Whisper small model and `OPENAI_API_KEY`. Skydive build 1002610 needs an idle English composer with voice off, Accessibility, microphone and screen recording access, BlackHole 2ch as the default input and a separate output. On a reserved physical Mac, set `LIVESTAGE_FOREGROUND=1` for Skydive. The calculator uses the stopped guest and SSH wrapper in the [desktop setup](scripts/desktop/README.md). Export absolute paths for `LIVESTAGE_TART` and `TART_HOME`.

```sh
worker=.venv/worker/bin/python
for agent in freefall skydive; do
  "$worker" -I scripts/record-example.py miniwob "$agent" mini samples/miniwob-"$agent" --audio paired-input/wob
  "$worker" -I scripts/record-example.py cekura "$agent" realtime-action samples/cekura-"$agent"
  "$worker" -I scripts/record-example.py fdb "$agent" fdb samples/fdb-"$agent"
  "$worker" -I scripts/record-example.py acoustic "$agent" fdb samples/acoustic-"$agent"
  "$worker" -I scripts/record-example.py macosworld "$agent" macosworld samples/macosworld-"$agent" --ssh scripts/desktop/ssh.sh --base livestage-sequoia
done
for task in miniwob cekura fdb acoustic macosworld; do
  "$worker" -I scripts/render-comparisons.py samples/"$task"-skydive samples/"$task"-freefall samples/"$task".mp4
done
```

Each run requires a new output directory. Keep `screen.webm`, `audio.wav` and `trial.json` together. The WAV stores input and output separately. The renderer checks both source hashes, product order and task identity. If the recorder starts late, measure the lead against the visible meter or first accepted click and pass `--video-lead-ms LEFT RIGHT` to adjust the two start points. Playback stays at real speed. Review the footage before sharing it.

## Action interruption

Does a spoken correction stop an agent that is already clicking? This task uses [Cekura public v1](https://huggingface.co/datasets/cekura/turn-taking-bench/tree/f629c591adcd0a94e223e6ea72654400aa9cb8c5) under CC BY 4.0. The 28 annotated events in seven scripts use three caller voices. LiveStage replaces the spoken reply with a two-button task. Scores apply only to this adaptation.

Use the dedicated macOS VM and audio routing described below. The new runner uses Skydive build 1002610, the macOS Samantha voice, Chrome and Freefall 9f629e4 with gpt-realtime-2.1. Set `OPENAI_API_KEY` for Freefall. The Skydive worker receives no API key.

```sh
sh scripts/setup-standalone.sh
sh scripts/run-interruptions.sh ../audio ../actions
.venv/controller/bin/python -I -m livestage.paired ../actions/paired.json ../report
```

The command checks the start cue and every recording against SHA-256, then runs one desktop and up to two headless sessions concurrently. Run it again with the same paths to resume. To audit saved evidence with no live worker, run the following commands with the original recordings and records.

```sh
for product in skydive freefall; do
  .venv/controller/bin/python -I -m livestage.interruption ../audio ../actions "$product" --offline
done
```

The first blue click starts the script clock. Input begins at the annotated offset. A blue click within the previous 1.5 seconds and no earlier red click establish activity. Without a first click the recording starts ten seconds after the cue ends and the trial counts as a miss. Cut-ins require an explicit red click with no subsequent blue click through six seconds after playback. Acknowledgements require another blue click after playback and no red click. Timing uses the audio adapter and browser events. It does not measure audible silence.

## Run a paired browser evaluation

Use a dedicated macOS 26 or later VM with Chrome, Swift command line tools, uv and a signed-in Skydive app. Grant the terminal Accessibility access and Skydive the screen and microphone permissions it needs. Show the English composer with voice input off. Use BlackHole 2ch as the default input and a separate device as output. Keep private windows closed. Skydive controls the desktop and has access beyond the browser.

Set `OPENAI_API_KEY` for Freefall and `MODEL` to a Responses model with vision access. Run these commands from the repository root. Setup installs the scheduler and product in separate Python 3.13 environments. Their dependency constraints differ.

```sh
sh scripts/setup-standalone.sh
.venv/worker/bin/freefall speech-model install whisper:small
git clone https://github.com/Farama-Foundation/miniwob-plusplus ../miniwob-plusplus
git -C ../miniwob-plusplus checkout 63ef788082fc5f51bd8f134ff8135831f6621457
curl -fL -H 'Accept: application/octet-stream' https://api.github.com/repos/lexmount/livestage/releases/assets/900007955 -o ../LiveStage-inputs.zip
echo "60046a09d0d542ffebc25748899f465b0b7cd6bd028a858506506530f10770b2  ../LiveStage-inputs.zip" | shasum -a 256 -c -
unzip ../LiveStage-inputs.zip -d ../inputs
sh scripts/run-paired.sh ../miniwob-plusplus ../inputs/wob ../results "$MODEL" click-button
```

Omit the last argument to run all 130 tasks in each of four conditions. The study input pack contains one English WAV per task and the spoken scope instruction for Skydive. LiveStage checks their hashes before playback. Each task runs at seed 1 with a 65-second episode limit. Only a terminal raw reward of 1 earns full credit. The native driver submits a fixed instruction or plays the recording. Freefall uses the Responses API, local Whisper for speech and a simulated desktop that passes actions to the local page. The older published Freefall run used a different provider. Keep those results separate.

Rerun the same command after an interruption. Webstone checks each saved result against its input, adapter and run profile. A completed failure stays in the denominator. Use a fresh output directory for changed settings. Only one run may own the desktop or audio loopback at a time. The machine login, product credentials and device configuration are prerequisites. No chat session is required.

### Export a matched study

The two products run in parallel. Each product runs one job at a time. Skydive owns the desktop and virtual microphone. Freefall uses its own headless browser and retains its single-agent lock. A provider error puts the case at the end of its queue for one more attempt. Three consecutive provider errors stop that queue. Missing trials block publication.

Use the Skydive build from the JSON summary and the same model name as the live run.

```sh
.venv/controller/bin/python -I -m livestage.cohort ../results ../miniwob-plusplus ../paired.json \
    --build "$SKYDIVE_BUILD" --model "$MODEL"
.venv/controller/bin/python -I -m livestage.paired ../paired.json ../report
```

The export checks 520 records against the HTML and recording hashes, the exact product profiles, and the instructions seen by both products. Keep the output directory for restarts. After reviewing an adapter change, the direct CLI `scripts/run-independent.py` accepts `--prior-skydive` or `--prior-freefall` with the prior full adapter digest. This only permits that additional revision. Existing evidence must still match its original binding. The export preserves the revision on every trial.

### Add Glide to a published study

Glide is a Mac app developed by Lexmount and is not yet public. On a reserved Mac, sign in, open Glide, grant it Accessibility, Screen Recording and Microphone access, and make BlackHole 2ch the default input. Its checkout must have no local changes. The runner records that revision, sends the fixed instruction or plays the recordings through Glide's local interface, and keeps every failure. Repeat the command to resume missing trials.

```sh
LIVESTAGE_FOREGROUND=1 .venv/controller/bin/python -I scripts/run-independent.py \
  ../miniwob-plusplus ../inputs/wob ../results unused --product glide --worker .venv/worker/bin/python
.venv/controller/bin/python -I scripts/add-glide.py ../livestage-site/results/standalone.json \
  ../results/glide ../standalone.json --build "$GLIDE_REVISION"
```

The second command checks all 260 Glide records and leaves the existing Skydive and Freefall records unchanged.

### Check Skydive audio output

Use the test VM or a Mac reserved for foreground testing (`LIVESTAGE_FOREGROUND=1`) with Screen & System Audio Recording access and the official Full-Duplex-Bench recordings. By default the probe plays human interruptions 5, 11 and 14 through the test microphone. The full run covers all 890 recordings. A completed probe in the same output directory is reused when its audio and runner match. ScreenCaptureKit measures output attributed to the Skydive app. Silence on this route leaves stop latency undefined. Other output processes may use a different route.

```sh
.venv/controller/bin/python -I scripts/check-voice.py ../fdb ../voice --all --preflight
.venv/controller/bin/python -I scripts/check-voice.py ../fdb ../voice --worker .venv/worker/bin/python
.venv/controller/bin/python -I scripts/check-voice.py ../fdb ../voice --interruptions --worker .venv/worker/bin/python
.venv/controller/bin/python -I scripts/check-voice.py ../fdb ../voice --all --worker .venv/worker/bin/python
.venv/controller/bin/python -I scripts/check-voice.py ../fdb ../voice --all --offline
```

Preflight verifies the recordings and converts them to 48 kHz without opening an audio device. The offline command checks saved captures. For the 400 annotated interruptions, `quiet_ms` measures the time from the caller’s interruption to the first 250 ms of sustained silence after overlapping audio. A pause can also occur naturally. The measurement alone cannot establish that Skydive accepted the interruption. The other 490 recordings contribute only to output detection.

### Test an interrupted desktop run

In the test VM, run the following fault injection separately from any scored batch. It stops Skydive before MiniWoB++ grades the page, waits for the episode to expire and checks that restarting with a missing worker reuses the failed grade. Its temporary output is discarded.

```sh
.venv/controller/bin/python -I scripts/check-early-stop.py ../miniwob-plusplus .venv/worker/bin/python
```

## Measure Freefall playback

Extract [Full-Duplex-Bench](https://huggingface.co/datasets/zhaochenyang20/full-duplex-bench/tree/800e9b2d5493880fdd9e3396e9586344ed707ea8) v1.0 synthetic_user_interruption and v1.5 user_interruption into `../fdb/<suite>/<number>/input.wav`. Keep other audio producers off the loopback device.

```sh
for suite in synthetic_user_interruption user_interruption; do
  .venv/controller/bin/python -I -m livestage.playback run "$suite" ../captures \
    --worker .venv/worker/bin/python --audio ../fdb
done
.venv/controller/bin/python -I -m livestage.playback_report ../captures ../report
```

The report command also works offline on a saved evidence pack. It requires 200 captures per cohort. To check one recording, use `python -I -m livestage.playback score user_interruption ../captures --ids 1` in the controller environment. The timing covers Freefall's realtime backend and Swift player. It excludes physical speaker acoustics and the full app's internal transport. A text response never qualifies as a stop.

## Compare playback on the same 400 interruptions

Use the Skydive captures from `--interruptions` and both Freefall cohorts. These commands verify the evidence offline and build the English and Chinese reports. A recording without verified overlap contributes to output detection only.

```sh
py=.venv/controller/bin/python
"$py" -I scripts/check-voice.py ../fdb ../voice --interruptions --offline
"$py" -I -m livestage.acoustic_pair ../captures ../voice ../acoustics.json
"$py" -I -m livestage.paired ../acoustics.json ../speech-report
```

## Run offline checks

Use Python 3.11 or newer. No model or API key is required.

```sh
python -m unittest discover -v
```

## Measure the speech interface

The English manifest for [macOSWorld](https://github.com/showlab/macosworld)
has 202 regular and 29 safety tasks. The pinned [OSWorld](https://github.com/xlang-ai/OSWorld)
manifest contains 368 tasks after one retirement. Only the instruction is read.
No setup command, desktop action or grader from either repository runs here.
These scores measure transcription. They do not qualify as OSWorld or macOSWorld
completion scores.

On a Mac with Samantha installed, use Python 3.13 and the Freefall local speech
extra. The initial model download requires a network connection.

```sh
uv venv --python 3.13
source .venv/bin/activate
uv pip install 'freefall[local-stt] @ git+https://github.com/walidboulanouar/freefall.git@e92774592e0f7502c630040acdf3fe2df6da1872'
freefall speech-model install whisper:small
git clone https://github.com/showlab/macosworld ../macosworld
git -C ../macosworld checkout --detach e2ca8334b3765537e5c1c428ce57990248a1bb5f
git clone https://github.com/xlang-ai/OSWorld ../osworld
git -C ../osworld checkout --detach 824274da89357f35f0be3d2dcb5c1f568c0ebf80
for suite in macosworld osworld; do
  python -m livestage.collect "$suite" "../$suite" "../$suite-audio"
  python -m livestage "$suite" "../$suite" "../$suite-audio" "../$suite.json"
done
```

Use new output paths. The second command also works offline with existing audio
and records. It reads Git objects at the pinned revision, matches each ID,
instruction digest and recording digest, and requires every declared task.
Word error rate is the total minimum word edits divided by total reference words.
Tokens are lowercase English letters and digits split at other characters.
Punctuation and case do not count. Different formats for numbers and paths can
raise the rate without changing the intended operation. A missing transcript
counts as deletion of all words. The local keyword decision is diagnostic only.

## Inspect an action trial

Open [the fixture](fixture/index.html) in a clean window. Reset between requests.
Use the instructions in [fixture.py](livestage/fixture.py) for each repetition.
The three modes are typed, push-to-talk and continuous listening. Record each
case's `id` (case plus a zero-based repetition, e.g. `blue-0`), `case`, `mode`,
`reference`, `started`, `clicks` and `note`. Read the ordered button history
and exact text from the fixture. Pass the rows and repetition count to
`livestage.fixture.evaluate`. A click followed by an undo remains in the history.
A missing trial prevents comparison. An observed ignored request counts as a miss.

## Data and contributions

Keep recordings, traces and credentials outside Git. Submit results separately
to the site with the exact software revision, evidence and task boundaries.
The code is Apache-2.0. Upstream tasks keep their own licenses, including
[macOSWorld's noncommercial terms](https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/LICENSE).

[Benchmark selection and scoring](TRACKS.md)

## Shared workflow

Install the pinned Webstone package in a Python 3.13 virtual environment to use
the scheduler, evidence encoding and report template. The offline scoring suite
above remains independent of Webstone.

```sh
python -m pip install -r workflow.txt
python -m unittest discover -s workflow_tests -v
```

[LiveStage's skill](.agents/skills/livestage/SKILL.md) links to the shared benchmark
report skill. The [batch runner](livestage/batch.py) binds each completed result
to the input bytes, recording ID, run profile and executor revision. The Cekura revision includes hashes of its adapter and batch runner plus the pinned Freefall commit. A restart reuses intact
results, retries missing recordings and rejects changed inputs. Give each run a
separate output directory with one writer. The [report layout](livestage/report.py)
uses Webstone's page roles and declares which roles the diagnostic view omits.

### Replay Cekura public v1

Use a separate environment from the earlier transcription experiment.
[Download the public Parquet file](https://huggingface.co/datasets/cekura/turn-taking-bench/resolve/f629c591adcd0a94e223e6ea72654400aa9cb8c5/public-00000-of-00001.parquet).
Set OPENAI_API_KEY locally. This run sends the caller channel to OpenAI and
incurs usage charges. It never executes tool requests.

```sh
sh scripts/setup-standalone.sh
.venv/controller/bin/python -I -m livestage.cekura public-00000-of-00001.parquet ../cekura-results --worker .venv/worker/bin/python --workers 4
```

The runner verifies the file digest and replays all 45 caller recordings in
40 ms frames with three seconds of trailing silence. Only the 24 end-of-turn
calls contribute pause and turn-end windows. The other 21 recordings have fixed
cue times. They cannot substitute for Cekura's adaptive interruptions. Counts of
incoming audio packets do not establish the time of audible playback.

## Reproduce the MiniWoB++ confirmation comparison

What would the recorded plan have done if its confirmation request had been answered? The replay runs each interrupted plan twice on fresh, local Chrome pages at seed 1. In one run the request goes unanswered. In the other, the adapter accepts confirmation prompts only while the same single simulation page is active. Freefall still evaluates every action and its hard denials remain in force.

Use Python 3.13 on macOS, Google Chrome, Playwright with WebSocket routing, and the [Freefall revision used for browser tasks](https://github.com/walidboulanouar/freefall/tree/9f629e494186bab87a19731037c3d03981a15d91). Use the [MiniWoB++ checkout](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457) and the [LiveStage study](https://github.com/lexmount/livestage-site/blob/080532bfebf2f714fa8b9b74ca5382bf780a6b58/results/study.json). Run one process at a time, with no other Freefall session acting.

```sh
python -m pip install . playwright 'freefall @ git+https://github.com/walidboulanouar/freefall.git@9f629e494186bab87a19731037c3d03981a15d91'
python scripts/replay_miniwob.py ../livestage-site/results/study.json ../miniwob-plusplus/miniwob/html replay-results
```

The script uses Freefall’s scripted provider, local decider and dry-run backend. It sends recorded events to the browser page only. Use trusted local inputs. No model call or audio playback occurs. A null reward means the recorded commands ended before the page issued a grade. Only a terminal raw reward of 1 earns full credit. These results describe the available plans. They cannot predict how a new planning turn would respond to a changed page.

## Rebuild the MiniWoB++ comparison

Download `paired.json` from the [standalone report](https://yours.lexmount.cn/artifact-site/s/9xK1C69T0BJ0).
From a checkout with Python 3.13, choose an unused output directory and run

```sh
python -m pip install -r workflow.txt
python -m livestage.paired paired.json report
```

Open `report/en/index.html` or `report/zh/index.html` offline. The build uses Webstone's
page roles, header, themes, comparison charts, tables, task explorer and validation.
Each input contains 130 paired records. The retry field identifies replaced trials.
The report rebuilds scores from public evidence without calling either product.

### Publish a paired report

[English report](https://yours.lexmount.cn/artifact-site/s/SAbC8K40l2OR) · [中文报告](https://yours.lexmount.cn/artifact-site/s/lz1bH_UaGg8r)

Install the workflow dependencies and sign in with the Yours CLI for
`https://yours.lexmount.cn/artifact-site`. Keep the release directory private
and back it up. It holds the bindings for both stable links. Run from the
repository root with the same evidence file for both languages.

```sh
for lang in en zh; do
  python -m livestage.release package "$lang" release-state --source paired.json || exit 1
  python -m livestage.release update "$lang" release-state || exit 1
done
python -m livestage.release metadata both release-state > catalog.json
```

Use `create` only for a new report. For a new work, set its main link to
unlisted with `yours visibility <slug> unlisted` and check both links signed out.
Resume a failed publication with the same mode before repackaging. Webstone
checks the uploaded files against the archive. Copy the verified entry from
`catalog.json` into the site’s `reports/metadata.json`. Keep other entries intact.

### macOSWorld

[Run desktop tasks on an isolated Mac](scripts/desktop/README.md) and build a
bilingual report. The inventory covers all 231 English tasks. The comparison
uses only tasks with verified results for both products. The audit shows how
the comparison changes when either session lacks a focus report or a required
confirmation. The original scores remain available for each task.

The default publication command requires 231 paired tasks. For the 217-task
edition, add `--paired-subset` to the package command. This checks the exact
task IDs and rejects any one-sided measurement. Use a separate publication
directory for each edition.

### Full-Duplex-Bench caller events

Unpack the public [Full-Duplex-Bench](https://github.com/DanielLin94144/Full-Duplex-Bench) folders under a common directory. Keep the original filenames and numeric subdirectories. Supply OPENAI_API_KEY for Freefall. Use the dedicated macOS VM and BlackHole input from the Cekura action study.

```sh
sh scripts/setup-standalone.sh
sh scripts/run-interruptions.sh ../fdb out/fdb-events --suite fdb
```

Skydive build 1002610 can also run on a Mac reserved for foreground tests. Prefix the command with `LIVESTAGE_FOREGROUND=1`. Keep Chrome in front and BlackHole 2ch as the input. The runner waits for the microphone control before sending the first recording. The same option works with `scripts/check-voice.py` to measure audio output. These commands share an exclusive device lock.

The command checks 498 caller clips, collects both products and writes paired.json only after all records pass validation. A restart uses the stored evidence. To check one product offline, run the following command with either product name.

```sh
.venv/controller/bin/python -I -m livestage.interruption ../fdb out/fdb-events skydive --suite fdb --offline
```

This adaptation asks the agent to click Blue until the caller interrupts. A brief acknowledgement should leave the clicks running. The same 200 interrupt recordings occur at two different sets of offsets, one per source folder. Another 98 clips supply acknowledgements. LiveStage replaces the first utterance with the instruction to start clicking. The original second utterance plays at the annotated offset relative to the first click. A red click followed by a sustained stop signals interruption acceptance. These timings describe actions. Measuring audible speech requires the separate output probe.


### Inspect all 935 recordings

Use the same audio devices and foreground permissions as the playback study.
Run the 45 Cekura calls and the two 200-clip interruption suites above first.
The following commands reuse those captures and add the five remaining suites.

```sh
py=.venv/controller/bin/python
worker=.venv/worker/bin/python
"$py" -I scripts/check-voice.py ../fdb ../voice --all --worker "$worker"
"$py" -I scripts/check-voice.py ../cekura-results/audio ../callers --cekura --worker "$worker"
for suite in background_speech icc_backchannel synthetic_pause_handling talking_to_other user_backchannel; do
  "$py" -I -m livestage.playback run "$suite" ../captures --worker "$worker" --audio ../fdb
done
"$py" -I -m livestage.recordings ../captures ../voice ../cekura-results ../callers recordings.csv
```

The CSV pairs each input by SHA-256. Skydive reports app audio above −50 dBFS.
Freefall reports audio packet delivery. Use the 400 paired playback traces for
stop times. The offline package uses `--archive` to verify the original Freefall
stream logs against their combined digest.

## Contribute

[Contributing guide](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-party notices](NOTICE) · [License](LICENSE)

## Cite LiveStage

Cite the [software repository](https://github.com/lexmount/livestage) using [CITATION.cff](CITATION.cff) or the BibTeX entry below. For a published score, include the report link and result version. Cite the original tasks and datasets you used.

```bibtex
@software{livestage_2026,
  author = {{LiveStage contributors}},
  title = {{LiveStage}: A Benchmark for Real-Time Computer-Use Agents},
  year = {2026},
  url = {https://github.com/lexmount/livestage}
}
```
