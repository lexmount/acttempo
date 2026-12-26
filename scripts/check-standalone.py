"""Exercise the installed CLI from an empty, offline working directory."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from livestage.playback import inventory

with tempfile.TemporaryDirectory() as tmp:
    suite = "synthetic_user_interruption"
    folder = Path(tmp) / suite
    folder.mkdir()
    key = suite + "/2"
    sha, start = inventory()[key]
    row = dict(
        id=key,
        sha=sha,
        seconds=15,
        maxLag=0.01,
        responses=[[start + 0.29, "interrupted"]],
        frames=[[i / 100, 0.1 if i / 100 < start + 0.3 else 0, ""] for i in range(1800)],
    )
    path = folder / "2.json"

    def check(*args):
        return subprocess.run(
            [sys.executable, "-I", "-m", "livestage.playback", "score", suite, tmp, *args],
            cwd=tmp,
            env={"PATH": tmp, "HOME": tmp},
            capture_output=True,
            text=True,
            timeout=30,
        )

    path.write_text(json.dumps(row))
    result = check("--ids", "2")
    if result.returncode or json.loads(result.stdout)["matched"] != 1:
        raise RuntimeError(result.stderr)
    if not check().returncode:
        raise RuntimeError("partial cohort accepted")
    from livestage.freefall_profile import DUPLEX, LIVE, REV

    live = dict(row, backend=LIVE, revision=REV)
    path.write_text(json.dumps(live))
    if check("--ids", "2", "--route", LIVE).returncode:
        raise RuntimeError("Matching Live recording failed offline")
    if not check("--ids", "2", "--route", DUPLEX).returncode or not check("--ids", "2").returncode:
        raise RuntimeError("Live recording accepted under a different profile")
    for other in (
        {"backend": DUPLEX, "revision": REV},
        {"backend": LIVE, "revision": "old"},
        {"backend": LIVE},
        {"revision": REV},
        {},
    ):
        second = dict(row, id=suite + "/1", sha=inventory()[suite + "/1"][0], **other)
        (folder / "1.json").write_text(json.dumps(second))
        if not check("--ids", "1", "2", "--route", LIVE).returncode:
            raise RuntimeError("Mixed playback profiles accepted")
    row["sha"] = "0" * 64
    path.write_text(json.dumps(row))
    if not check("--ids", "2").returncode:
        raise RuntimeError("changed recording accepted")

    import os
    from unittest.mock import patch

    from livestage.worker import device_lock, invoke

    for tool in (
        "freefall-games.py",
        "osworld-fetch.py",
        "osworld-client.py",
        "osworld-batch.py",
        "osworld-progress.py",
        "desktop/remote.py",
        "retry-limits.py",
        "add-glide.py",
        "desktop/coverage.py",
        "desktop/inputs.py",
        "check-voice.py",
        "record-example.py",
        "render-comparisons.py",
    ):
        subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve().parent / tool), "--help"],
            cwd=tmp,
            env={"PATH": tmp, "HOME": tmp},
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=30,
        )
    for cli in (
        "osworld",
        "osworld_compare",
        "osworld_results",
        "interruption",
        "browser_live",
        "game_live",
        "cohort",
        "playback",
        "cekura",
        "playback_report",
        "recordings",
    ):
        subprocess.run(
            [sys.executable, "-I", "-m", "livestage." + cli, "--help"],
            cwd=tmp,
            env={"PATH": tmp, "HOME": tmp},
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=30,
        )
    invalid = subprocess.run(
        [sys.executable, "-I", "-m", "livestage.cli", "games", tmp, "--check"],
        cwd=tmp,
        env={"PATH": tmp, "HOME": tmp},
        capture_output=True,
        timeout=20,
    )
    if invalid.returncode == 0 or b"Interrupted" not in invalid.stderr:
        raise RuntimeError("Game Bench accepted an incomplete directory")
    with patch.dict(os.environ, HOME=tmp, HOST_SECRET="must-not-leak", OPENAI_API_KEY="fake"):
        with patch("subprocess.check_output", return_value="VirtualMac2,1"), device_lock():
            try:
                with device_lock():
                    raise RuntimeError("shared audio device acquired twice")
            except RuntimeError as exc:
                if "device busy" not in str(exc):
                    raise
        probe = Path(tmp) / "probe"
        probe.write_text(
            f"#!{sys.executable} -I\n"
            + """
import json,sys,os
assert sys.argv[1:]==["-I","-m","livestage.worker"]
_,kind,settings=json.load(sys.stdin)
assert os.environ.get("LIVESTAGE_FOREGROUND")==settings.get("expected")
assert os.environ["PATH"]==os.defpath
assert "HOST_SECRET" not in os.environ
assert ("OPENAI_API_KEY" in os.environ)==(kind not in ("skydive","glide","games"))
print('{"ok":true}')
"""
        )
        probe.chmod(0o700)
        for kind in ("skydive", "glide", "games", "browser", "playback", "cekura"):
            if not invoke(probe, kind)["ok"]:
                raise RuntimeError("Bad worker environment")

        with patch.dict(os.environ, LIVESTAGE_FOREGROUND="1"):
            invoke(probe, "skydive", expected="1")
            invoke(probe, "glide", expected="1")
            invoke(probe, "browser")

    import livestage

    installed = Path(livestage.__file__).parent
    for name in (
        "interruptions.tsv",
        "Voice.swift",
        "Launcher.swift",
        "games.json",
        "wob.tsv",
        "miniwob.tsv",
        "fdb.tsv",
    ):
        if not (installed / name).stat().st_size:
            raise RuntimeError(f"Empty asset {name}")

# Exercise the installed OSWorld reader and exporter with no CLI tools, credentials or network.
with tempfile.TemporaryDirectory() as tmp:
    from livestage.osworld import RELEASE

    base = Path(tmp)
    trials = []
    for i in range(1, 109):
        for product in ("skydive", "freefall"):
            uid = f"{i:03}"
            trial = dict(id=uid, product=product, sha256="a" * 64)
            trials.append(trial)
            trace = base / "runs" / product / uid / "trace"
            trace.mkdir(parents=True)
            result = dict(
                trial,
                release=RELEASE,
                score=0.5,
                seconds=3,
                actions=0,
                trace="trace",
                status="finish",
                model="1002633" if product == "skydive" else "gpt-6-luna",
            )
            if product == "freefall" and i <= 4:
                result["status"] = ("unconfirmed", "unknown_focus", "denied", "max_turns")[i - 1]
            (trace / "initial.jpg").write_bytes(b"private test frame")
            (trace / "steps.json").write_text("[]")
            (trace / "result.json").write_text(json.dumps(result))
            (trace.parent / "result.json").hardlink_to(trace / "result.json")
    (base / "plan.json").write_text(
        json.dumps(dict(tasks_verified=True, release=RELEASE, trials=trials))
    )

    def offline(*args):
        return subprocess.run(
            [sys.executable, "-I", *args],
            cwd=tmp,
            env={"PATH": tmp, "HOME": tmp},
            capture_output=True,
            text=True,
            timeout=30,
        )

    summary = offline(
        str(Path(__file__).with_name("osworld-progress.py").resolve()),
        tmp,
        "--require-complete",
        "--review",
    )
    summary.check_returncode()
    if len(json.loads(summary.stdout)["paired"]) != 108:
        raise RuntimeError("Paired coverage mismatch")
    output = offline("-m", "livestage.osworld_results", tmp)
    output.check_returncode()
    if len(json.loads(output.stdout)["rows"]) != 108 or "private" in output.stdout:
        raise RuntimeError("Unexpected OSWorld export")
    reasons = [r["freefall"]["status"] for r in json.loads(output.stdout)["rows"][:4]]
    if reasons != ["unconfirmed", "unknown_focus", "denied", "max_turns"]:
        raise RuntimeError("Terminal reasons changed during export")
    (base / "runs/freefall/052/result.json").unlink()
    if not offline("-m", "livestage.osworld_results", tmp).returncode:
        raise RuntimeError("Export accepted a missing counterpart")
