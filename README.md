# OStone

**Benchmarking how AI agents see, hear, and act.**

[![CI](https://github.com/lexmount/ostone/actions/workflows/check.yml/badge.svg)](https://github.com/lexmount/ostone/actions/workflows/check.yml)
[![License](https://img.shields.io/badge/code-Apache--2.0-51735b)](LICENSE)
[![Reports](https://img.shields.io/badge/Reports-OStone-51735b)](https://lexmount-ostone.pages.dev/)

The **O** in OStone stands for **Omni**. OStone (pronounced *Oh Stone*) evaluates computer use and multimodal interaction. Can an agent follow a spoken correction, find the right control and leave the application in the requested state?

[Webstone](https://github.com/lexmount/webstone) evaluates browsers and web tools. OStone uses its scheduling, evidence and reporting tools for desktop and voice tasks.

[Quickstart](#run-offline-checks) · [Evaluation tracks](TRACKS.md) · [Website](https://github.com/lexmount/ostone-site) · [Report generator](ostone/paired.py)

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
  python -m ostone.collect "$suite" "../$suite" "../$suite-audio"
  python -m ostone "$suite" "../$suite" "../$suite-audio" "../$suite.json"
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
Use the instructions in [fixture.py](ostone/fixture.py) for each repetition.
The three modes are typed, push-to-talk and continuous listening. Record each
case's `id` (case plus a zero-based repetition, e.g. `blue-0`), `case`, `mode`,
`reference`, `started`, `clicks` and `note`. Read the ordered button history
and exact text from the fixture. Pass the rows and repetition count to
`ostone.fixture.evaluate`. A click followed by an undo remains in the history.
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

[OStone's skill](.agents/skills/ostone/SKILL.md) links to the shared benchmark
report skill. The [batch runner](ostone/batch.py) binds each completed result
to the input bytes, recording ID, run profile and executor revision. The Cekura revision includes hashes of its adapter and batch runner plus the pinned Freefall commit. A restart reuses intact
results, retries missing recordings and rejects changed inputs. Give each run a
separate output directory with one writer. The [report layout](ostone/report.py)
uses Webstone's page roles and declares which roles the diagnostic view omits.

### Replay Cekura public v1

Use a separate environment from the earlier transcription experiment.
[Download the public Parquet file](https://huggingface.co/datasets/cekura/turn-taking-bench/resolve/f629c591adcd0a94e223e6ea72654400aa9cb8c5/public-00000-of-00001.parquet).
Set OPENAI_API_KEY locally. This run sends the caller channel to OpenAI and
incurs usage charges. It never executes tool requests.

```sh
python -m pip install pyarrow soundfile 'freefall @ git+https://github.com/walidboulanouar/freefall.git@9f629e494186bab87a19731037c3d03981a15d91'
python -m ostone.cekura public-00000-of-00001.parquet ../cekura-results --workers 4
```

The runner verifies the file digest and replays all 45 caller recordings in
40 ms frames with three seconds of trailing silence. Only the 24 end-of-turn
calls contribute pause and turn-end windows. The other 21 recordings have fixed
cue times. They cannot substitute for Cekura's adaptive interruptions. Counts of
incoming audio packets do not establish the time of audible playback.

## Reproduce the MiniWoB++ confirmation comparison

What would the recorded plan have done if its confirmation request had been answered? The replay runs each interrupted plan twice on fresh, local Chrome pages at seed 1. In one run the request goes unanswered. In the other, the adapter accepts confirmation prompts only while the same single simulation page is active. Freefall still evaluates every action and its hard denials remain in force.

Use Python 3.13 on macOS, Google Chrome, Playwright with WebSocket routing, and the [Freefall revision used for browser tasks](https://github.com/walidboulanouar/freefall/tree/9f629e494186bab87a19731037c3d03981a15d91). Use the [MiniWoB++ checkout](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457) and the [OStone study](https://github.com/lexmount/ostone-site/blob/080532bfebf2f714fa8b9b74ca5382bf780a6b58/results/study.json). Run one process at a time, with no other Freefall session acting.

```sh
python -m pip install . playwright 'freefall @ git+https://github.com/walidboulanouar/freefall.git@9f629e494186bab87a19731037c3d03981a15d91'
python scripts/replay_miniwob.py ../ostone-site/results/study.json ../miniwob-plusplus/miniwob/html replay-results
```

The script uses Freefall’s scripted provider, local decider and dry-run backend. It sends recorded events to the browser page only. Use trusted local inputs. No model call or audio playback occurs. A null reward means the recorded commands ended before the page issued a grade. Only a terminal raw reward of 1 earns full credit. These results describe the available plans. They cannot predict how a new planning turn would respond to a changed page.

## Rebuild the MiniWoB++ comparison

Download `paired.json` from the [standalone report](https://lexmount-ostone-reports.pages.dev/en/reproduce.html).
From a checkout with Python 3.13, choose an unused output directory and run

```sh
python -m pip install -r workflow.txt
python -m ostone.paired paired.json report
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
  python -m ostone.release package "$lang" release-state --source paired.json || exit 1
  python -m ostone.release update "$lang" release-state || exit 1
done
python -m ostone.release metadata both release-state > catalog.json
```

Use `create` only for a new report. For a new work, set its main link to
unlisted with `yours visibility <slug> unlisted` and check both links signed out.
Resume a failed publication with the same mode before repackaging. Webstone
checks the uploaded files against the archive. Copy the verified entry from
`catalog.json` into the site’s `reports/metadata.json`. Keep other entries intact.
