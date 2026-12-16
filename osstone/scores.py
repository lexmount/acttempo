"""Offline scoring. No browser, provider account or model required."""

import re


def align(reference, hypothesis):
    """Return reference token count and minimum word edits, including insertions."""
    left, right = (re.findall(r"[a-z0-9]+", text.lower()) for text in (reference, hypothesis))
    if not left:
        raise ValueError("No English reference tokens")
    row = list(range(len(right) + 1))
    for index, token in enumerate(left, 1):
        previous, row = row, [index]
        for j, actual in enumerate(right, 1):
            row.append(min(previous[j] + 1, row[-1] + 1, previous[j - 1] + (token != actual)))
    return len(left), row[-1]


def score(target, state):
    """Check the entire observable state, including ordered side effects."""
    for record in (target, state):
        if not isinstance(record, dict) or set(record) != {"clicks", "note"}:
            raise ValueError("Expected an ordered click history and a note")
        if not isinstance(record["note"], str) or not isinstance(record["clicks"], list):
            raise ValueError("Invalid fixture state")
        if not all(isinstance(x, str) for x in record["clicks"]):
            raise ValueError("Invalid click")
    return state == target


def compare(cases, results):
    """Require complete case identity, including repetition, for every arm."""
    keys = set(cases)
    if not keys or len(keys) != len(cases) or not results:
        raise ValueError("Expected unique cases and at least one method")
    summary = {}
    for method, observations in results.items():
        if observations.keys() != keys or not all(type(x) is bool for x in observations.values()):
            raise ValueError(f"Missing, unexpected or unscored observations for {method}")
        failed = [key for key in cases if not observations[key]]
        summary[method] = dict(passed=len(keys) - len(failed), total=len(keys), failed=failed)
    return summary
