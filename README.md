<div align="center">

<h1>LiveStage</h1>

**English** · [简体中文](https://github.com/lexmount/livestage/blob/main/docs/README.zh-CN.md)

[![CI](https://github.com/lexmount/livestage/actions/workflows/check.yml/badge.svg)](https://github.com/lexmount/livestage/actions/workflows/check.yml)
[![PyPI](https://img.shields.io/pypi/v/livestage?color=356a91)](https://pypi.org/project/livestage/)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-356a91)](https://github.com/lexmount/livestage/blob/main/pyproject.toml)
[![License: Apache 2.0](https://img.shields.io/badge/code-Apache--2.0-51735b)](https://github.com/lexmount/livestage/blob/main/LICENSE)
[![Leaderboard](https://img.shields.io/badge/Leaderboard-livestage.lexmount.io-51735b)](https://livestage.lexmount.io/)

[Results](#results) · [Quickstart](#quickstart) · [Tracks](#evaluation-tracks) · [Approach](#evaluation-approach) · [Live runs](#prepare-a-new-live-run) · [Submit results](#submit-results) · [Contributing](https://github.com/lexmount/livestage/blob/main/CONTRIBUTING.md)

</div>

**LiveStage is an open-source evaluation framework for real-time computer-use agents.** It brings together benchmarks for desktop and browser tasks, timed games and full-duplex voice interactions.

## Results

<p align="center">
  <a href="https://livestage.lexmount.io/#overview-title"><img src="https://raw.githubusercontent.com/lexmount/livestage/main/docs/assets/results.svg" width="560" alt="Skydive leads Freefall on all six shared benchmarks, with the widest gaps in games and Mac app tasks."></a>
</p>

Dec 25, 2026 · OSWorld shows the mean score out of 100. The other five axes show pass rates.

**[Full leaderboard, reports and trial records](https://livestage.lexmount.io/#overview-title)** · [Freefall vs. Skydive](https://yours.page/s/XEw5CvmHiuOE)

## For agents

Copy one of these into your coding agent.

To check the published scores:

```text
Follow https://github.com/lexmount/livestage#reproduce-the-published-comparison to recompute the Skydive and Freefall scores from the public trial records, build the English reports, and tell me whether they match the leaderboard.
```

To evaluate an agent:

```text
Install and use the LiveStage evaluation skill at https://github.com/lexmount/livestage/blob/main/.agents/skills/livestage/SKILL.md to evaluate [what you want to compare].
```

## Quickstart

With Python 3.11 or newer, install LiveStage from [PyPI](https://pypi.org/project/livestage/) and build a report from published trial records:

```sh
pip install livestage
curl -fLO https://raw.githubusercontent.com/lexmount/livestage-site/main/results/fdb-action.json
livestage report fdb-action.json report
```

Open `report/en/index.html`. It covers all 498 interruption trials, with a page for each one showing what the agent clicked and when. You need no account, API key or desktop session.

`livestage snapshot fdb-action.json` prints the leaderboard data as JSON, and `livestage --help` lists the other commands.

### Reproduce the published comparison

This recomputes all seven published results and rebuilds their reports. It needs Git, Python 3.13 and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/lexmount/livestage.git
git clone https://github.com/lexmount/livestage-site.git
cd livestage
uv venv --python 3.13 .venv/controller
uv pip install --python .venv/controller/bin/python -r workflow.txt .
.venv/controller/bin/python -I scripts/reproduce.py ../livestage-site ../reports
```

`../reports/summary.json` holds the counts. Each study has a report at `../reports/<study>/en/index.html`. This confirms how the saved trials were scored. To see how an agent performs today, start a [new live run](#prepare-a-new-live-run). [More on reproducing results](https://github.com/lexmount/livestage/blob/main/docs/reproduce.md)

## Evaluation tracks

| Track | Question | Benchmarks | Run it |
| --- | --- | --- | --- |
| Computer tasks | Can it finish the job? | [macOSWorld](https://github.com/showlab/macosworld) ([217 tasks](scripts/desktop/tasks.csv), [local setup](scripts/desktop/README.md#run-all-217-tasks-without-aws)), [MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus), [OSWorld v2.1](https://github.com/xlang-ai/OSWorld-V2) | [Mac](https://github.com/lexmount/livestage/blob/main/scripts/desktop/README.md) · [Browser](https://github.com/lexmount/livestage/blob/main/docs/running.md#run-a-paired-browser-evaluation) · [Ubuntu](https://github.com/lexmount/livestage/blob/main/docs/osworld.md) |
| Games | Can it keep up with a moving screen? | [Game Bench](https://yours.lexmount.com/artifact-site/s/ALJn_HAWlm4P) | [Guide](https://github.com/lexmount/livestage/blob/main/docs/running.md#run-game-bench) |
| Interruptions | Does it stop for “wait” and carry on through “mm-hm”? | [Full-Duplex-Bench](https://github.com/DanielLin94144/Full-Duplex-Bench), [Cekura](https://huggingface.co/datasets/cekura/turn-taking-bench) | [Full-Duplex-Bench](https://github.com/lexmount/livestage/blob/main/docs/running.md#full-duplex-bench-caller-events) · [Cekura](https://github.com/lexmount/livestage/blob/main/docs/running.md#action-interruption) |

The interruption tests adapt the original recordings to a task with two buttons, so their scores are not comparable with those benchmarks' own leaderboards. [TRACKS.md](https://github.com/lexmount/livestage/blob/main/TRACKS.md) explains how each track is scored and which benchmarks we considered.

## Evaluation approach

```mermaid
flowchart LR
    A["Same tasks<br/>and recordings"]:::input --> B["Each agent runs<br/>through its adapter"]:::run
    B --> C["Save clicks, audio<br/>and final state"]:::evidence
    C --> D["Grade<br/>the outcome"]:::score
    D --> E["Report with<br/>every trial"]:::evidence
    classDef input fill:#eff6ff,stroke:#60a5fa,color:#1e3a8a
    classDef run fill:#f5f3ff,stroke:#a78bfa,color:#4c1d95
    classDef evidence fill:#f0fdf4,stroke:#4ade80,color:#14532d
    classDef score fill:#fffbeb,stroke:#fbbf24,color:#78350f
```

1. **Give every agent the same test.** Paired agents get the same tasks, recordings and time limits. Reports state the differences we could not remove, such as how each product reaches the desktop.
2. **Grade what happened.** Scores come from the page, the application state, the click record or the captured audio. An agent saying “done” earns nothing. Some OSWorld tasks use that benchmark's own model judge.
3. **Keep the failures.** A finished trial that failed stays in the total. An interrupted run resumes only its missing trials. If a setup problem forces a rerun, the report identifies the replaced trials.
4. **Measure one thing at a time.** Understanding speech, stopping an action and falling silent are separate results. A missing measurement is reported as missing.

<details>
<summary>Watch Skydive and Freefall respond to an interruption</summary>

![Skydive and Freefall side by side. Each clicks Blue until the caller interrupts. Skydive switches to Red and Freefall keeps clicking Blue.](https://raw.githubusercontent.com/lexmount/livestage/main/docs/assets/interruption.gif)

*Both agents were told to click Blue and switch to Red when interrupted. Orange rings mark clicks. This is a real-time example recording and does not count toward the scores.*

</details>

## Prepare a new live run

A live run drives a real product. It can control the keyboard and pointer, record the screen and incur API charges, so use a dedicated Mac or a macOS virtual machine with no personal files.

[Live evaluation guide](https://github.com/lexmount/livestage/blob/main/docs/running.md) covers machine setup, input downloads and the command for each benchmark. OSWorld v2.1 also needs an [Ubuntu host](https://github.com/lexmount/livestage/blob/main/docs/osworld.md).

### Add your own agent

Adding an agent currently takes code. You need a driver that sends it a typed or spoken task, stops it, and records its version. The Glide driver in [browser_live.py](https://github.com/lexmount/livestage/blob/main/livestage/browser_live.py) is a compact example, and [worker.py](https://github.com/lexmount/livestage/blob/main/livestage/worker.py) shows how drivers are launched. The paired reports are built around Skydive and Freefall, so [open an issue](https://github.com/lexmount/livestage/issues/new/choose) before you start and we can agree on how your results will appear.

## Submit results

Send scores and evidence to the [website repository](https://github.com/lexmount/livestage-site#for-agents), with the exact agent version and task set. Keep recordings, traces and credentials out of this repository.

## Data and licenses

LiveStage code is licensed under [Apache 2.0](https://github.com/lexmount/livestage/blob/main/LICENSE). Upstream tasks and recordings keep their own terms, including [macOSWorld's noncommercial license](https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/LICENSE). OSWorld v2.1 tasks require access from their authors. See [third-party notices](https://github.com/lexmount/livestage/blob/main/NOTICE).

| Repository | What it holds |
| --- | --- |
| [livestage](https://github.com/lexmount/livestage) | Runners, agent adapters, scoring and report generator |
| [livestage-site](https://github.com/lexmount/livestage-site) | Leaderboard and published trial records |
| [Webstone](https://github.com/lexmount/webstone) | Sister project for browsers and web tools. LiveStage uses its scheduler and report template |

## Contribute

Bug reports, scoring corrections, new agents and harder tasks are all welcome. Start with [CONTRIBUTING](https://github.com/lexmount/livestage/blob/main/CONTRIBUTING.md) or [open an issue](https://github.com/lexmount/livestage/issues/new/choose).

[Development guide](https://github.com/lexmount/livestage/blob/main/docs/development.md) · [Changelog](https://github.com/lexmount/livestage/blob/main/CHANGELOG.md) · [Security](https://github.com/lexmount/livestage/blob/main/SECURITY.md)

## Cite LiveStage

Cite the software with [CITATION.cff](https://github.com/lexmount/livestage/blob/main/CITATION.cff) or the entry below. For a published score, add the report link and date. Please also cite the original benchmarks you used.

```bibtex
@software{livestage_2026,
  author = {{LiveStage contributors}},
  title = {{LiveStage}: An Evaluation Framework for Real-Time Computer-Use Agents},
  year = {2026},
  url = {https://github.com/lexmount/livestage}
}
```
