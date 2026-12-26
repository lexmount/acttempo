"""Run one provider request with a minimal environment in the product virtualenv."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path


def code_id():
    h = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        h.update(path.name.encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def require_vm():
    # A foreground session requires a per-process opt-in.
    try:
        model = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "hw.model"], text=True, timeout=5, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Cannot verify a dedicated macOS VM") from exc
    if not model.startswith("VirtualMac") and not (
        model.startswith("Mac") and os.environ.get("LIVESTAGE_FOREGROUND") == "1"
    ):
        raise RuntimeError("Live device access requires a dedicated macOS VM")


@contextmanager
def device_lock():
    import fcntl

    require_vm()
    directory = Path.home() / "Library" / "Caches" / "livestage"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "devices.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("LiveStage desktop or audio device busy") from exc
        yield


def invoke(python, kind, **kwargs):
    native = kind in ("skydive", "glide", "games")
    env = {
        "PATH": os.defpath,
        "HOME": str(Path.home()),
    }
    if native and os.getenv("LIVESTAGE_FOREGROUND") == "1":
        env["LIVESTAGE_FOREGROUND"] = "1"
    if not native:
        env["OPENAI_API_KEY"] = os.environ["OPENAI_API_KEY"]
    if kind == "playback" and kwargs.get("route"):
        env["GEMINI_API_KEY"] = os.environ["GEMINI_API_KEY"]
    timeout = 230
    if kind == "games":
        timeout = 14400 if kwargs.get("mode") == "test" else 300
    with tempfile.TemporaryDirectory() as tmp:
        try:
            result = subprocess.run(
                [str(python.absolute()), "-I", "-m", "livestage.worker"],
                cwd=tmp,
                env=env,
                input=json.dumps([code_id(), kind, kwargs], default=str),
                text=True,
                stdout=subprocess.PIPE,
                check=True,
                timeout=timeout,
            )
        finally:
            if kind in ("skydive", "games") and (Path(tmp) / "skydive.active").exists():
                subprocess.run([kwargs["launcher"], "stop"], env=env, check=True, timeout=10)
            if kind == "glide" and (Path(tmp) / "glide.active").exists():
                from .browser_live import glide_halt

                glide_halt()
    return json.loads(result.stdout)


async def main():
    expected, kind, kw = json.load(sys.stdin)
    if expected != code_id():
        raise ValueError("Reinstall both LiveStage environments")
    if kind == "games":
        from .game_live import run

        return await run(**kw)
    if kind == "cekura":
        from .cekura import run

        return await asyncio.wait_for(run(Path(kw["path"])), 160)
    if kind == "playback":
        from .playback import capture

        return await capture(Path(kw["path"]), Path(kw["player"]), kw.get("route"))
    if kind == "skydive":
        from .browser_live import trial

        return await trial(Path(kw["path"]), kw["arm"], Path(kw["wav"]), None, Path(kw["launcher"]))
    if kind == "glide":
        from .browser_live import trial

        return await trial(Path(kw["path"]), kw["arm"], Path(kw["wav"]), None, glide=True)
    if kind == "browser":
        from .browser_live import trial

        return await trial(
            Path(kw["path"]),
            kw["arm"],
            Path(kw["wav"]),
            kw["model"],
            official=kw.get("official", False),
        )
    raise ValueError("Unknown runner")


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), allow_nan=False))
