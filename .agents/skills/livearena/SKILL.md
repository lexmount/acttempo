---
name: livearena
description: Evaluate spoken computer-use agents and audit paired evidence for LiveArena reports.
---

Use the [shared benchmark report skill](https://github.com/lexmount/webstone/blob/64a8613a9d685252480e4213718eafdccd6d3d37/.agents/skills/benchmark-report/SKILL.md) and its evaluation design, audit, presentation and release references. The local entry point below covers computer-use inputs. Webstone's browser CLI has no native Mac adapter.

1. Identify the measurement. A transcript, endpoint, live reply, screen observation and graded application state answer different questions. Read TRACKS.md. Freeze the edition, split, ordered case IDs, input hashes, product versions, resources, timing window, repetition count and permitted actions.
2. Check one bounded sample per product with matched inputs. Keep native sessions on isolated desktops. Disable real transactions and outgoing messages. Keep videos, simulations and third-party reproductions outside product scores.
3. For independent recordings use livearena.batch.replay. Use one worker for a shared device. Change output directories when the input, adapter or profile changes. Save raw evidence outside Git.
4. Compare the observed cases to the frozen inventory by ID and digest, including all failures. Use the suite's grader. Report unrun cases separately and withhold a paired comparison until both products cover the same inventory and protocol.
5. Use livearena.report.layout for diagnostic reports. Validate every rendered route against the shared template. Keep speech transcripts private unless the release permits redistribution. Run both test suites in README.md.

For each live run, follow the repository's [reproducibility requirements](../../../AGENTS.md). Use the installed commands from README.md and preserve their versioned outputs. A session-assisted trial cannot fill a missing case in a standalone cohort.
