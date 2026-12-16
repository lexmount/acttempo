# Measuring a voice-operated computer

A spoken request can fail before the planner sees it. It can also produce the right words and the wrong click. OSStone reports the following measurements separately.

| Question | First choice | Primary outcome | Useful control |
|---|---|---|---|
| Does the agent know when to listen or stop? | [Full-Duplex-Bench](https://github.com/DanielLin94144/Full-Duplex-Bench) | Early takeover, response after interruption, unwanted takeover on background speech | Freefall's [endpoint replay](https://github.com/walidboulanouar/freefall/blob/9f629e494186bab87a19731037c3d03981a15d91/BENCHMARKS.md) for speech boundaries |
| Does the spoken request survive transcription? | [Talk2AgentBench](https://arxiv.org/abs/2609.38867) | Edits per reference word and changes to command acceptance | Read the same prompts with one synthetic voice |
| Does it notice the right change on screen? | [DuplexWorld-Omni](https://arxiv.org/abs/2612.14354) | Positive visual cues handled and distractors ignored, separately | [OVO-Bench](https://github.com/JoeLeelyf/OVO-Bench) for streaming perception without action |
| Can it use the desktop? | [macOSWorld](https://github.com/showlab/macosworld) for Mac apps and [OSWorld v2](https://github.com/xlang-ai/OSWorld-V2) for long workflows | Binary state checks, partial credit, elapsed time and safety violations | [MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus) for browser controls |
| Can it keep working through a spoken correction? | [DuplexWorld-Omni computer use](https://github.com/duplexworld/duplexworld-benchmark/tree/main/omni) | All three stages passed on a single call, by task | Paired typed and spoken runs on the same initial state |

## Comparability

Run each product with the same starting snapshot, task, account permissions, budget and confirmation policy. Rotate the input order. Reset the environment before each repetition. Capture the first screen, an independent event log and the final application state. Keep native product runs separate from integrations that replace the product's planner, tools or audio path.

For speech, retain both input and output channels on one clock. Mark user speech onset and offset, the agent's first audible response, the last audible sample after a user interruption, and the final action. A speech detector finding a new sound says nothing about whether the agent stopped or yielded. Report unwanted actions on negative controls separately.

For continuous video, allow only frames already available at decision time. Record capture timestamps, delivered frame rate, dropped frames and the age of the frame behind each action. When the client exposes WebRTC statistics, report round-trip time, packet loss and jitter alongside the interaction trace. Leave transport fields empty for local replay or a WebSocket bridge. Never treat a server's first token as an audible response.

For desktop work, use the suite's native reset and evaluator in an isolated guest. Report completed tasks over all assigned tasks, with infrastructure failures and missing observations listed separately. Report completion time with its success denominator and timeout budget. Compare products on identical tasks. Resample whole tasks for uncertainty intervals, keeping their voices and repeats together.

## Offline scoring

The functions in [tracks.py](osstone/tracks.py) accept observed outcomes. For pause handling, pass ordered start/end pairs and annotated pause intervals in seconds. For MiniWoB, supply the expected task IDs and both input arms at one seed. Only a terminal raw reward of one counts as full credit. For DuplexWorld, pass scored (task, trial, success) triples for a single system and world. Every task receives one vote regardless of repeat count.
