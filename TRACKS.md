# Measuring a voice-operated computer

A spoken request can fail before the planner sees it. It can also produce the right words and the wrong click. LiveStage reports the following measurements separately.

| Question | First choice | Primary outcome | Useful control |
|---|---|---|---|
| Does the agent know when to listen or stop? | [Full-Duplex-Bench](https://github.com/DanielLin94144/Full-Duplex-Bench) | Early takeover, response after interruption, unwanted takeover on background speech | Freefall's [endpoint replay](https://github.com/walidboulanouar/freefall/blob/9f629e494186bab87a19731037c3d03981a15d91/BENCHMARKS.md) for speech boundaries |
| Does the spoken request survive transcription? | [Talk2AgentBench](https://arxiv.org/abs/2609.38867) | Edits per reference word and changes to command acceptance | Read the same prompts with one synthetic voice |
| Does it notice the right change on screen? | [DuplexWorld-Omni](https://arxiv.org/abs/2612.14354) | Positive visual cues handled and distractors ignored, separately | [OVO-Bench](https://github.com/JoeLeelyf/OVO-Bench) for streaming perception without action |
| Can it use the desktop? | [macOSWorld](https://github.com/showlab/macosworld) for Mac apps and [OSWorld v2](https://github.com/xlang-ai/OSWorld-V2) for long workflows | Binary state checks, partial credit, elapsed time and safety violations | [MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus) for browser controls |
| Can it keep working through a spoken correction? | [DuplexWorld-Omni computer use](https://github.com/duplexworld/duplexworld-benchmark/tree/main/omni) | All three stages passed on a single call, by task | Paired typed and spoken runs on the same initial state |

## Ubuntu desktop

[OSWorld v2.1](docs/osworld.md) measures how much of each of 108 tasks an agent completes on a remote Ubuntu desktop. The mean includes partial credit. The full-credit rate counts only tasks that earned one point.

## Play Games

[Game Bench](https://yours.lexmount.com/artifact-site/s/ALJn_HAWlm4P) measures real-time
control with a mouse and keyboard. Each game has one vote. Keep all 50 games in
the denominator, including games the agent gave up on. The native score awards
two points for a clear and up to one point for incomplete progress. The official
seed-1 run used the Chinese page. Its public results support offline scoring only.
[Run Game Bench](docs/running.md#run-game-bench) for a new English session with
Skydive. Practice runs, interrupted sessions and partial inventories are excluded.

## Comparability

Run each product with the same starting snapshot, task, account permissions, budget and confirmation policy. Rotate the input order. Reset the environment before each repetition. Capture the first screen, an independent event log and the final application state. Keep native product runs separate from integrations that replace the product's planner, tools or audio path.

For speech, retain both input and output channels on one clock. Mark user speech onset and offset, the agent's first audible response, the last audible sample after a user interruption, and the final action. A speech detector finding a new sound says nothing about whether the agent stopped or yielded. Report unwanted actions on negative controls separately.

For continuous video, allow only frames already available at decision time. Record capture timestamps, delivered frame rate, dropped frames and the age of the frame behind each action. When the client exposes WebRTC statistics, report round-trip time, packet loss and jitter alongside the interaction trace. Leave transport fields empty for local replay or a WebSocket bridge. Never treat a server's first token as an audible response.

For desktop work, use the suite's native reset and evaluator in an isolated guest. Report completed tasks over all assigned tasks, with infrastructure failures and missing observations listed separately. Report completion time with its success denominator and timeout budget. Compare products on identical tasks. Resample whole tasks for uncertainty intervals, keeping their voices and repeats together.

## Offline scoring

The functions in [tracks.py](livestage/tracks.py) accept observed outcomes. For pause handling, pass ordered start/end pairs and annotated pause intervals in seconds. For MiniWoB, supply the expected task IDs and both input arms at one seed. Only a terminal raw reward of one counts as full credit. For DuplexWorld, pass scored (task, trial, success) triples for a single system and world. Every task receives one vote regardless of repeat count.

## Coverage for the English comparison

| Track | Three benchmarks | Scope and exclusions |
|---|---|---|
| Spoken input and turn-taking | [Talk2AgentBench](https://huggingface.co/datasets/tterumiimurett1/Talk2AgentBench/tree/a521bf8725f37cce415f3f20c790f471b4574fc4), [Full-Duplex-Bench](https://github.com/DanielLin94144/Full-Duplex-Bench), [Cekura](https://huggingface.co/datasets/cekura/turn-taking-bench/tree/f629c591adcd0a94e223e6ea72654400aa9cb8c5) | Count unique audio separately from listening conditions. Distinguish input boundaries, reply packets and audible speech. |
| Streaming perception | [OVO-Bench](https://github.com/JoeLeelyf/OVO-Bench), [VideoFDB](https://arxiv.org/abs/2605.30256), [AV-DuplexBench](https://arxiv.org/abs/2612.11004) | OVO measures online vision. VideoFDB includes visual generation, which a voice-only output cannot supply. Preserve the original modalities when reporting official scores. |
| Desktop and GUI actions | [macOSWorld](https://github.com/showlab/macosworld), [OSWorld](https://github.com/xlang-ai/OSWorld), [MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus) | Prioritize native Mac state checks. A browser reward is a control. A transcript cannot pass a desktop task. |
| Spoken tasks with screen feedback | [DuplexWorld-Omni](https://arxiv.org/abs/2612.14354), [VisualWebArena](https://github.com/web-arena-x/visualwebarena), [WorkArena L1](https://github.com/ServiceNow/WorkArena) | Only the first suite natively combines live audio and visual cues. The other two require spoken adaptations. Preserve the original application grader and report adapted results separately. |

A paired result requires both products to receive the same inputs, timing,
permissions and task budget. Published footage and external system scores
stay outside that denominator. A missing run earns no score.
