"""Validated study adapters shared by the report, CLI and leaderboard."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from . import (
    acoustic_pair,
    action_report,
    cohort,
    cohort_report,
    desktop_overview,
    desktop_report,
    games,
    osworld_report,
    paired,
    performance,
)
from .catalog import EDITIONS, OBSERVATIONS, identify


@dataclass(frozen=True)
class Adapter:
    track: str
    renderer: ModuleType
    read: Callable
    stamp: tuple[str, str]
    review: str | None = None
    timing: bool = True


ADAPTERS = {
    "games": Adapter("games", games, games.read, ("Seed 1", "局面编号 1"), timing=False),
    "ubuntu": Adapter("desktop", osworld_report, osworld_report.rows, ("Ubuntu", "Ubuntu")),
    "legacy": Adapter("computer-use", paired, paired.validate, ("Legacy", "早期版"), timing=False),
    "browser": Adapter(
        "computer-use", cohort_report, cohort.pair, ("Standalone", "独立运行版"), "browser"
    ),
    "desktop_suite": Adapter(
        "desktop", desktop_report, desktop_report.pair, ("", ""), timing=False
    ),
    "desktop": Adapter(
        "desktop", desktop_overview, desktop_overview.rows, ("e2ca833", "e2ca833"), "desktop"
    ),
    "action": Adapter(
        "interaction",
        action_report,
        action_report.pair,
        ("Action interruption", "操作打断"),
        "action",
    ),
    "playback": Adapter(
        "interaction", acoustic_pair, acoustic_pair.rows, ("Playback interruption", "语音打断")
    ),
}


class Study:
    def __init__(self, raw):
        self.raw = raw
        self.digest = hashlib.sha256(raw).hexdigest()
        self.data = json.loads(raw)
        self.edition = identify(self.data)
        self.spec = EDITIONS[self.edition]
        self.kind = self.spec["kind"]
        self.adapter = ADAPTERS[self.kind]
        args = [self.spec["corpus"]] if "corpus" in self.spec else []
        rows = self.adapter.read(self.data, *args)
        self.rows = self.data if self.kind == "legacy" else rows
        if self.kind == "action":
            self.data["outcomes"] = action_report.outcomes(self.rows)

    def pages(self, t):
        args = [self.data["profiles"]] if self.kind == "browser" else []
        return self.adapter.renderer.sections(self.rows, t, self.digest, *args)

    def stamp(self, t):
        if self.kind == "desktop_suite":
            return desktop_report.copy_for(self.edition, t)[0]
        return t(*self.adapter.stamp)

    def samples(self):
        for row in self.rows:
            group = row["arm"]
            if self.kind == "games":
                yield dict(group=group, **{p: run["passed"] for p, run in row["runs"].items()})
                continue
            if self.kind == "ubuntu":
                yield dict(group=group, skydive=row["skydive"]["score"], freefall=row["freefall"]["score"])
                continue
            if self.kind == "playback":
                yield dict(
                    group=acoustic_pair.label(row).replace(".", "_"),
                    skydive=row["sky_active"],
                    freefall=row["free_active"],
                )
                continue
            if self.kind == "desktop" and not row["done"]:
                continue
            if self.kind == "action":
                group = {"barge_in": "stop", "backchannel": "continue"}[group]
            if self.kind in ("browser", "legacy"):
                group = "spoken" if group == "audio" else group
            sample = dict(group=group, skydive=row["sky"] == 1, freefall=row["free"] == 1)
            if "glide" in row:
                sample["glide"] = row["glide"] == 1
            yield sample

    def snapshot(self):
        return dict(
            edition=self.edition,
            **({"points": {p: games.points(self.rows, p) for p in games.products(self.rows)}} if self.kind == "games" else {}),
            sha256=self.digest,
            benchmark=self.spec["benchmark"],
            samples=list(self.samples()),
            observation=OBSERVATIONS.get(self.digest),
            performance=performance.timings(self.data) if self.adapter.timing else None,
        )


def snapshots(paths):
    return [Study(Path(path).read_bytes()).snapshot() for path in paths]
