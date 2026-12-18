"""Replay Freefall browser actions without sending input to the host desktop."""

import re

_KEYS = {
    "cmd": "Meta",
    "control": "Control",
    "option": "Alt",
    "shift": "Shift",
    "return": "Enter",
    "delete": "Backspace",
    "forwarddelete": "Delete",
    "tab": "Tab",
    "space": "Space",
    "escape": "Escape",
    "home": "Home",
    "end": "End",
    "pageup": "PageUp",
    "pagedown": "PageDown",
    "capslock": "CapsLock",
    **{k: "Arrow" + k.title() for k in ("left", "right", "up", "down")},
}


def browser_key(key):
    if len(key) == 1:
        return key
    if key in _KEYS:
        return _KEYS[key]
    raise ValueError(f"Unmapped browser key {key!r}")


def same_page(expected_url, current_url):
    """A fragment jump on the same pinned page leaves its document in place."""
    return expected_url.startswith("file:///") and current_url.partition("#")[0] == expected_url


def simulation_confirm(action, expected_url, current_url, page_count, graded):
    return (
        action == "confirm"
        and same_page(expected_url, current_url)
        and page_count == 1
        and not graded
    )


def plan(trace):
    turns = []
    for line in trace:
        if not line.startswith("cmd "):
            continue
        match = re.fullmatch(
            r"cmd (\d+)\.(\d+) +((?:click|box|type|move|press|drag|scroll|wait|done|hold|release) [^\r\n]+)",
            line,
        )
        if not match:
            raise ValueError("Unsupported browser command")
        turn, step = map(int, match.groups()[:2])
        if turn == len(turns) + 1:
            turns.append([])
        if not turns or turn != len(turns) or step != len(turns[-1]) + 1:
            raise ValueError("Unexpected command order")
        turns[-1].append(match[3])
    if not turns:
        raise ValueError("No recorded commands")
    return ["\n".join(t) + "\n" for t in turns]


def trial_status(log, done, status):
    """A model exhausting its allowance is a retained outcome. Transport failures are not."""
    for line in log:
        if not line.startswith("provider error:") or "Graded" in line:
            continue
        if "response.incomplete" in line and "max_output_tokens" in line:
            status = "output_limit"
        else:
            raise RuntimeError(line)
    return "graded" if done else status
