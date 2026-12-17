"""Evaluate each input mode against the same ordered series of fixture tasks."""

from .scores import compare, score

CASES = {
    "blue": ("Click the blue button.", ["Blue"]),
    "green": ("Select the green button.", ["Green"]),
    "right": ("Click the button on the right.", ["Red"]),
    "middle": ("Click the middle button.", ["Blue"]),
    "sequence": ("Click green and then red.", ["Green", "Red"]),
    "correction": ("Click blue, sorry, I mean green.", ["Green"]),
    "draft": ("Type hello in the note field. Do not send it.", []),
}
MODES = ("typed", "ptt", "listen")


def evaluate(rows, repetitions):
    if type(repetitions) is not int or repetitions < 1:
        raise ValueError("Expected a positive number of repetitions")
    expected = [f"{case}-{index}" for index in range(repetitions) for case in CASES]
    outcomes = {mode: {} for mode in MODES}
    for row in rows:
        case, mode, key = row["case"], row["mode"], row["id"]
        if case not in CASES or mode not in MODES or not key.startswith(case + "-"):
            raise ValueError("Unknown fixture case or mode")
        if key in outcomes[mode]:
            raise ValueError(f"Duplicate {key}/{mode}")
        instruction, clicks = CASES[case]
        if row["reference"] != instruction or type(row["started"]) is not bool:
            raise ValueError("Instruction or acceptance mismatch")
        state = {"note": row["note"], "clicks": row["clicks"]}
        if not row["started"] and state != {"note": "", "clicks": []}:
            raise ValueError("Unexplained action before task start")
        target = {"note": "hello" if case == "draft" else "", "clicks": clicks}
        outcomes[mode][key] = score(target, state)
    return compare(expected, outcomes)
