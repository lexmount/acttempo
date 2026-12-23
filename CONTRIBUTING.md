# Contributing to LiveStage

Use the [runner repository](https://github.com/lexmount/livestage) for tasks, adapters and scoring. Submit leaderboard results, evidence links and dashboard changes to [livestage-site](https://github.com/lexmount/livestage-site#for-agents).

## Check a change

Use Python 3.13 and Node.js 22. Follow the [installation steps](README.md#reproduce-the-published-comparison) first. From the repository root, run:

```sh
.venv/controller/bin/python -m unittest discover
.venv/controller/bin/python -m unittest discover -s workflow_tests
node --test scripts/desktop/remote.test.mjs
```

For a scoring change, include a small example that would give the wrong score before the fix. Rebuild the [published comparison](README.md#reproduce-the-published-comparison) in a fresh directory and explain any changed counts. An offline replay cannot establish how a new agent performs.

For a new live task, include a command that prepares the inputs, runs the agent and grades the result. Document the app version, permissions and reset steps. Follow the [evaluation requirements](AGENTS.md) and credit the [upstream sources](NOTICE).

## Open a pull request

Use a short title such as `fix: count a spoken interruption once`. Describe what a user can reproduce, which checks you ran and any effect on existing results. Remove account details and private recordings before sharing evidence. Follow the [security policy](SECURITY.md) for sensitive reports.
