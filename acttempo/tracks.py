"""Score independent measurements without combining unlike denominators."""

import math
from collections import defaultdict
from statistics import mean

from .scores import compare


def pause_split(events, spans):
    """Did a speech endpoint occur inside an annotated pause? Times in seconds."""
    if not events or len(events) % 2 or not spans:
        raise ValueError("Expected complete speech segments and annotated pauses")
    last = 0
    for i, (kind, t) in enumerate(events):
        if kind != ("start", "end")[i % 2] or not math.isfinite(t) or t < last:
            raise ValueError("Invalid speech boundary")
        last = t
    if any(not 0 <= a < b or not math.isfinite(b) for a, b in spans):
        raise ValueError("Invalid pause")
    return any(a <= t <= b for a, b in spans for kind, t in events if kind == "end")


def paired_tasks(ids, rows):
    """Compare paired MiniWoB raw terminal rewards for one seed."""
    outcomes = {"typed": {}, "audio": {}}
    references = {}
    for row in rows:
        key, arm, ref = row["id"], row["arm"], row["reference"]
        done, reward = row["done"], row["reward"]
        if (
            arm not in outcomes
            or key in outcomes[arm]
            or not ref
            or references.setdefault(key, ref) != ref
        ):
            raise ValueError("Duplicate or mismatched trial")
        if (
            type(done) is not bool
            or type(reward) not in (float, int)
            or not math.isfinite(reward)
            or (not done and reward != 0)
        ):
            raise ValueError("Invalid task reward")
        outcomes[arm][key] = done and reward == 1
    return compare(ids, outcomes)


def task_rate(trials):
    """Mean of per-task success rates over scored trials, as in DuplexWorld-Omni."""
    tasks = defaultdict(dict)
    for task, trial, passed in trials:
        if type(passed) is not bool or trial in tasks[task]:
            raise ValueError("Expected one binary outcome per scored trial")
        tasks[task][trial] = passed
    if not tasks:
        raise ValueError("No scored tasks")
    return mean(mean(r.values()) for r in tasks.values())
