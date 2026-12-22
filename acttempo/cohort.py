"""Verify and pair independently collected MiniWoB++ runs before publication."""

import argparse
import json
import math
import re
from pathlib import Path

from harness.record_io import canonical_json_sha256, file_sha256

from .browser_live import PIN


def recordings():
    d = dict(
        line.split("\t") for line in Path(__file__).with_name("wob.tsv").read_text().splitlines()
    )
    if len(d) != 130:
        raise ValueError("Incomplete benchmark inventory")
    return d


def check_grade(r):
    if not isinstance(r["done"], bool) or type(r["elapsed_ms"]) is not int or r["elapsed_ms"] < 0:
        raise ValueError("Invalid trial state")
    if r["done"]:
        if type(r["raw"]) not in (int, float) or not math.isfinite(r["raw"]):
            raise ValueError("Missing terminal grade")
    elif r["raw"] is not None:
        raise ValueError("Unfinished trial has a grade")


def pair(study):
    if "prior_600" in study:
        from .budget import baseline

        baseline(study)
    prompts = recordings()
    profiles = study["profiles"]
    revisions = study["revisions"]
    if study["edition"] != "standalone-1" or set(study["runs"]) != {"sky", "free"}:
        raise ValueError("Invalid study")
    if study["html"] != dict(
        line.split("\t")
        for line in Path(__file__).with_name("miniwob.tsv").read_text().splitlines()
    ):
        raise ValueError("Unrecognized local benchmark")
    if (
        profiles["sky"]["audio"].get("scope")
        != "37243b44acf1f0c4bccdebe04b98a3613d4804baaa93503bdb0c2d32214b21d2"
    ):
        raise ValueError("Unexpected scope prompt")
    rows = []
    for provider in ("sky", "free"):
        if not revisions[provider] or not all(
            re.fullmatch("[a-f0-9]{64}", v) for v in revisions[provider]
        ):
            raise ValueError("Missing runner version")
        if set(study["runs"][provider]) != {"typed", "audio"}:
            raise ValueError("Missing condition")
    for arm in ("typed", "audio"):
        for provider in ("sky", "free"):
            if set(study["runs"][provider][arm]) != set(prompts):
                raise ValueError("Incomplete inventory")
        for key in sorted(prompts):
            trial = {}
            for provider in ("sky", "free"):
                row = dict(study["runs"][provider][arm][key])
                digest = row.pop("digest")
                if digest != canonical_json_sha256(row, allow_nan=False):
                    raise ValueError("Damaged trial")
                profile = profiles[provider][arm]
                source = prompts[key] if arm == "audio" else study["html"][key]
                binding = canonical_json_sha256([row["revision"], profile, key, source])
                r = row["result"]
                if (
                    row["binding"] != binding
                    or row["revision"] not in revisions[provider]
                    or r["id"] != key
                    or r["arm"] != arm
                    or profile["arm"] != arm
                    or profile["suite"] != PIN
                    or profile["seed"] != 1
                    or profile["zoom"] != 2
                    or profile["provider"]
                    != ("skydive" if provider == "sky" else "freefall-responses")
                ):
                    raise ValueError("Mismatched trial")
                check_grade(r)
                trial[provider] = r
            a, b = trial["sky"], trial["free"]
            if (
                not a["done"]
                or not a["reference"]
                or a["reference"] != b["reference"]
                or (arm == "typed" and b["task"] != a["reference"])
                or b["model"] != profiles["free"][arm]["model"]
            ):
                raise ValueError(f"Different task or model for {key}")
            rows.append(
                dict(
                    id=key,
                    arm=arm,
                    prompt=a["reference"],
                    sky=a["raw"],
                    free=b["raw"],
                    done=b["done"],
                    status=b["status"],
                    sky_ms=a["elapsed_ms"],
                    free_ms=b["elapsed_ms"],
                    heard=b["task"],
                    actions=b["actions"],
                    approvals=b["approvals"],
                    audio=prompts[key] if arm == "audio" else None,
                )
            )
    if any(a["prompt"] != b["prompt"] for a, b in zip(rows[:130], rows[130:], strict=True)):
        raise ValueError("Task differs across modalities")
    for provider in ("sky", "free"):
        left, right = [dict(profiles[provider][k]) for k in ("typed", "audio")]
        left.pop("arm")
        right.pop("arm")
        right.pop("scope", None)
        if left != right:
            raise ValueError("Configuration changed between arms")
    return rows


def collect(root, checkout, model, build):
    profiles = {}
    revisions = {}
    runs = {}
    html = {k: file_sha256(checkout / "miniwob/html/miniwob" / (k + ".html")) for k in recordings()}
    for name in ("sky", "free"):
        profiles[name] = {}
        runs[name] = {}
        for arm in ("typed", "audio"):
            profile = dict(suite=PIN, seed=1, zoom=2, arm=arm)
            folder = root / arm
            if name == "sky":
                profile.update(model=None, provider="skydive", build=build)
                folder = root / "skydive" / arm
                if arm == "audio":
                    profile["scope"] = (
                        "37243b44acf1f0c4bccdebe04b98a3613d4804baaa93503bdb0c2d32214b21d2"
                    )
            else:
                profile.update(
                    model=model,
                    provider="freefall-responses",
                    freefall="9f629e494186bab87a19731037c3d03981a15d91",
                )
            profiles[name][arm] = profile
            entries = {p.stem: json.loads(p.read_bytes()) for p in folder.glob("*.json")}
            if len(entries) != 130:
                raise ValueError(f"{name} {arm}: {len(entries)}/130 trials")
            runs[name][arm] = entries
            revisions[name] = sorted(
                set(revisions.get(name, [])) | {x["revision"] for x in entries.values()}
            )
    study = dict(
        edition="standalone-1", profiles=profiles, revisions=revisions, html=html, runs=runs
    )
    pair(study)
    return study


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("checkout", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--model", required=True)
    p.add_argument("--build", required=True)
    a = p.parse_args()
    study = collect(a.root, a.checkout, a.model, a.build)
    a.output.write_text(json.dumps(study, sort_keys=True, allow_nan=False))
