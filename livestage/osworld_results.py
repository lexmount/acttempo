"""Export scores and timing without publishing the gated task content."""

import argparse
import json
import os
from pathlib import Path

from .osworld import RELEASE, numeric_score, pending

PRODUCTS = ("skydive", "freefall")
IDS = [f"{i:03}" for i in range(1, 109)]
STOPS = {
    "finish",
    "step_limit",
    "max_turns",
    "timeout",
    "denied",
    "unconfirmed",
    "unknown_focus",
    "asked",
    "done",
    "stopped",
    "message_limit",
    "output_limit",
    "policy_refusal",
}


def check_trial(record, product):
    keys = {"score", "actions", "first_ms", "elapsed_ms", "status", "model"}
    if product == "freefall":
        keys.add("max_tokens")
        if isinstance(record, dict) and "input_mode" in record:
            if record["input_mode"] != "live-guest-v1":
                raise ValueError("Unknown input mode")
            keys.add("input_mode")
            if "decision_errors" in record:
                keys.add("decision_errors")
                if type(record["decision_errors"]) is not int or record["decision_errors"] < 0:
                    raise ValueError("Invalid decision error count")
        if isinstance(record, dict) and "guest_confirmations" in record:
            keys.add("guest_confirmations")
            count = record["guest_confirmations"]
            if type(count) is not int or count < 0:
                raise ValueError("Invalid approval count")
    if not isinstance(record, dict) or set(record) != keys:
        raise ValueError("Unexpected trial fields")
    if not 0 <= numeric_score(record) <= 1 or record["status"] not in STOPS:
        raise ValueError("Invalid score or terminal reason")
    if product == "freefall":
        if record["model"] != "gpt-6-luna" or record["max_tokens"] not in (4096, 16384):
            raise ValueError("Unknown Freefall configuration")
    elif not (
        isinstance(record["model"], str)
        and record["model"].isascii()
        and record["model"].isdigit()
        and len(record["model"]) <= 12
    ):
        raise ValueError("Unknown Skydive build")
    for key in ("actions", "elapsed_ms"):
        if type(record[key]) is not int or record[key] < 0:
            raise ValueError("Invalid duration or action count")
    first = record["first_ms"]
    if (first is None) != (record["actions"] == 0) or (
        first is not None and (type(first) is not int or not 0 <= first <= record["elapsed_ms"])
    ):
        raise ValueError("Inconsistent first action time")


def public_trial(result, steps):
    first = next(
        (round(t * 1000) for t, cmd, _ in steps if cmd != "screen" and not cmd.startswith("ask ")),
        None,
    )
    status = result["status"]
    if len(steps) == 200 and (
        (result["product"] == "skydive" and status == "timeout")
        or (result["product"] == "freefall" and status == "stopped" and result.get("keyboard") == "guest-v1")
    ):
        status = "step_limit"
    record = dict(
        score=numeric_score(result),
        actions=result["actions"],
        elapsed_ms=round(result["seconds"] * 1000),
        first_ms=first,
        status=status,
        model=result["model"],
    )
    if result["product"] == "freefall":
        # Early trials used the original 4,096-token executor before explicit logging.
        if (
            result.get("keyboard") == "guest-v1"
            and result.get("decider") == "openai:gpt-6-luna"
            and result.get("recordings")
        ):
            record["input_mode"] = "live-guest-v1"
            counts = result.get("decisions", {})
            if any(name in counts for name in ("step_done", "needs_replan", "errors")):
                record["decision_errors"] = counts.get("errors", 0)
        record["max_tokens"] = result.get("max_tokens", 4096)
        if "guest_confirmations" in result:
            record["guest_confirmations"] = result["guest_confirmations"]
    check_trial(record, result["product"])
    return record


def validate(data):
    if (
        set(data) != {"edition", "rows"}
        or data["edition"] != RELEASE
        or len(data["rows"]) != len(IDS)
    ):
        raise ValueError("Expected the complete OSWorld v2.1 cohort")
    for uid, row in zip(IDS, data["rows"], strict=True):
        if set(row) != {"id", *PRODUCTS} or row["id"] != uid:
            raise ValueError("Expected one ordered row per task")
        for product in PRODUCTS:
            check_trial(row[product], product)
    return data["rows"]


def export(root):
    plan = json.loads((root / "plan.json").read_bytes())
    runs = root / "runs"
    for product in PRODUCTS:
        if pending(
            plan, runs, product, IDS, confirm_guest=os.getenv("OSWORLD_CONFIRM_GUEST") == "1"
        ):
            raise ValueError(f"Incomplete cohort for {product}")
    rows = []
    for uid in IDS:
        row = {"id": uid}
        for product in PRODUCTS:
            folder = runs / product / uid
            result = json.loads((folder / "result.json").read_bytes())
            steps = json.loads((folder / result["trace"] / "steps.json").read_bytes())
            row[product] = public_trial(result, steps)
        rows.append(row)
    data = dict(edition=RELEASE, rows=rows)
    validate(data)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(export(parser.parse_args().directory), indent=2, allow_nan=False))
