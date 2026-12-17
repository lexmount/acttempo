"""Generate an offline study from pinned tasks and recorded recognition outputs."""

import argparse
import json
import math
from pathlib import Path

from .corpus import EDITIONS, digest, load
from .scores import align


def evaluate(tasks, folder):
    cases = []
    for task in tasks:
        uid = task["id"]
        record = folder / (uid + ".json")
        audio = folder / "audio" / (uid + ".wav")
        if any(
            p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(folder.resolve())
            for p in (record, audio)
        ):
            raise ValueError(f"Missing or linked evidence for {uid}")
        data = json.loads(record.read_bytes())
        if any(data[key] != task[key] for key in ("id", "family", "source")):
            raise ValueError(f"Task mismatch for {uid}")
        if data["audio"] != digest(audio.read_bytes()):
            raise ValueError(f"Recording mismatch for {uid}")
        if not all(type(data[key]) is bool for key in ("clean", "gate")):
            raise ValueError("Invalid gate decision")
        if not all(
            type(data[key]) in (float, int) and math.isfinite(data[key]) and data[key] > 0
            for key in ("seconds", "recognition")
        ):
            raise ValueError("Invalid recording or recognition duration")
        if not isinstance(data["error"], str) or not isinstance(data["text"], str):
            raise ValueError("Invalid recognition result")
        words, edits = align(task["reference"], data["text"])
        cases.append(
            {
                **task,
                **{
                    k: data[k]
                    for k in (
                        "audio",
                        "seconds",
                        "recognition",
                        "text",
                        "error",
                        "clean",
                        "gate",
                    )
                },
                "words": words,
                "edits": edits,
            }
        )
    if not cases:
        raise ValueError("Empty cohort")
    return dict(
        words=sum(r["words"] for r in cases),
        edits=sum(r["edits"] for r in cases),
        cases=cases,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=EDITIONS)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("recordings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = evaluate(load(args.checkout, args.suite), args.recordings)
    result.update(suite=args.suite, revision=EDITIONS[args.suite][1])
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
