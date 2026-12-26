"""Run a pinned Game Bench checkout offline in Chrome, using the installed Freefall worker."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from livestage.freefall_profile import LUNA, REV, settings

RUNNER = "629ae696aa6d7d3c1aa86319e67a728cca392cf322de7badf14e3a2d1700238b"
PAGE = "65546f57c08500d12788b7f61b1da8cfadb4291e2abfe0169812895d80ebf08d"


def verified(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected Game Bench input {path.name}")
    return raw.decode()


def prepare(checkout, out, *, animated=False):
    source = verified(checkout / "runners/freefall_run.py", RUNNER)
    html = verified(checkout / "index.html", PAGE)
    # Retain the game's planner prompt, native deadlines, frame transport and scoring.
    changes = [
        (
            "from freefall.decide.local import LocalDecider",
            "from livestage.freefall_profile import decisions",
        ),
        ("KillSwitch(), LocalDecider()", "KillSwitch(), decisions()"),
        (
            "await page.add_init_script(STORE)",
            """await page.add_init_script(STORE + ';localStorage.setItem("game-bench-lang","zh")')""",
        ),
        (
            "return True  # the page is the agent's own test",
            """return not verdict.force and page.url=="http://game-bench.test/" and ctx.pages==[page]""",
        ),
        (
            'b = await pw.chromium.launch(channel="chrome")',
            'b = await pw.chromium.launch(channel="chrome",env={"PATH":os.defpath,"HOME":os.environ["HOME"]})',
        ),
        (
            'await page.goto("http://game-bench.test/")',
            'await ctx.route_web_socket("**/*", lambda ws: ws.close()); await page.goto("http://game-bench.test/")',
        ),
    ]
    if animated:
        # A changing canvas can cancel a turn before its first action. Keep
        # risk checks, confirmation and verification on every game input.
        changes.append(("BrainConfig(max_turns=", "BrainConfig(replan_check=False,max_turns="))
    for before, after in changes:
        if source.count(before) != 1:
            raise ValueError("Unexpected upstream runner")
        source = source.replace(before, after)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (out / "runner.py").write_text(source)
    (out / "index.html").write_text(html)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--pilot", action="store_true", help="One minute of play, no score")
    p.add_argument(
        "--animated",
        action="store_true",
        help="Disable mid-turn replanning only in the isolated game",
    )
    p.add_argument(
        "--tokens",
        type=int,
        choices=[600, 4096],
        default=600,
        help="600 for the app default, 4096 for Game Bench's budget",
    )
    a = p.parse_args()
    cfg = settings()
    from freefall.safety.acting import acting

    with acting():
        pass  # Fail before starting a timed session when another worker owns input.
    out = a.out.resolve()
    prepare(a.checkout, out, animated=a.animated)
    profile = dict(
        freefall=REV,
        model=LUNA,
        decider=cfg.decider,
        tokens=a.tokens,
        suite=PAGE,
        runner=RUNNER,
        adapter=hashlib.sha256((out / "runner.py").read_bytes()).hexdigest(),
        language="zh",
        pilot=a.pilot,
        replan_check=not a.animated,
    )
    (out / "profile.json").write_text(json.dumps(profile))
    env = dict(HOME=str(Path.home()), PATH=os.defpath, OPENAI_API_KEY=os.environ["OPENAI_API_KEY"])
    subprocess.run(
        [
            sys.executable,
            "-I",
            out / "runner.py",
            "--html",
            out / "index.html",
            "--out",
            out,
            "--minutes",
            "1" if a.pilot else "240",
            "--max-tokens",
            str(a.tokens),
            "--model",
            LUNA,
        ],
        check=True,
        env=env,
        cwd=out,
        timeout=180 if a.pilot else 15000,
    )
    logs = [json.loads(line) for line in (out / "log.jsonl").read_text().splitlines()]
    if not any(x.get("frames", 0) > 0 for x in logs) or not any(x["kind"] == "event" for x in logs):
        raise RuntimeError("No recorded frames or input")
    if any(x["kind"] == "event_error" for x in logs):
        raise RuntimeError("Browser input failed")
    if not a.pilot and not json.loads((out / "record.json").read_bytes()):
        raise RuntimeError("Incomplete game session")


if __name__ == "__main__":
    main()
