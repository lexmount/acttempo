# Reproducible evaluations

Every new live benchmark needs a checked-in command that prepares its inputs, drives the product, records evidence and runs the grader. Document the required product build, account, devices, permissions and reset state. An operator may provision the machine. The benchmark must handle every trial after launch.

Keep chat tools, host agents, operator actions and manual grading out of the trial path. Call products through an explicit adapter. Use the installed worker with a minimal environment. Add the command to scripts/check-standalone.py and exercise the real product on a bounded case before publishing scores.

Keep the input inventory and recording hashes under version control. Preserve terminal failures. Resume missing cases only. Reject stale evidence and interrupted captures. Test a clean install, a restart without an available provider, and at least one invalid input. An offline replay and a fresh product run answer different questions. Identify each one in the report.
