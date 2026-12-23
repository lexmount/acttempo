"""Separate frozen study definitions and evidence-bound editorial notes from rendering."""

import json
from pathlib import Path


def _load(name):
    return json.loads(Path(__file__).with_name(name + ".json").read_bytes())


DESKTOP_SUITES = _load("desktop_suites")
OBSERVATIONS = _load("observations")
EDITIONS = _load("editions")
for edition, suite in DESKTOP_SUITES.items():
    EDITIONS[edition] = dict(
        kind="desktop_suite",
        suite="macOSWorld",
        benchmark="macosworld",
        key="macosworld-" + edition.removesuffix("-1"),
        titles=suite["titles"],
        summary=suite["summary"],
    )


def identify(data):
    if isinstance(data, list):
        return "legacy"
    edition = data.get("edition") if isinstance(data, dict) else None
    if edition not in EDITIONS or edition in ("macosworld-217", "legacy"):
        raise ValueError(f"Unknown evidence edition: {edition}")
    return edition
