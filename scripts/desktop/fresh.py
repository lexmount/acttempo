"""Run one benchmark command in a disposable APFS clone of a stopped Tart guest."""

import argparse
import ctypes
import fcntl
import ipaddress
import json
import os
import subprocess
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path


def clone(source, target):
    # Do not fall back to a full copy if APFS cloning is unavailable.
    if source.is_symlink() or not source.is_file():
        raise ValueError("Expected a regular Tart file")
    lib = ctypes.CDLL(None, use_errno=True)
    if lib.clonefile(os.fsencode(source), os.fsencode(target), 0):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


class BootExit(RuntimeError):
    pass


@contextmanager
def fresh(tart, home, name, ssh):
    # macOS may need time to release the last host-only interface.
    with ExitStack() as stack:
        try:
            ip = stack.enter_context(boot(tart, home, name, ssh))
        except BootExit:
            time.sleep(90)
            ip = stack.enter_context(boot(tart, home, name, ssh))
        yield ip


@contextmanager
def boot(tart, home, name, ssh):
    if not name or name.startswith((".", "-")) or "/" in name:
        raise ValueError("Expected a local guest name")
    base = home / "vms" / name
    if base.is_symlink() or not base.is_dir():
        raise ValueError("Expected a local guest directory")
    local = {"HOME": str(Path.home()), "PATH": os.defpath}
    env = dict(local, TART_HOME=str(home), TART_NO_AUTO_PRUNE="1")

    def stopped():
        info = json.loads(
            subprocess.check_output([tart, "get", name, "--format", "json"], env=env, timeout=15)
        )
        if (
            info.get("State") != "stopped"
            or info.get("OS") != "darwin"
            or info.get("DiskFormat") != "raw"
        ):
            raise RuntimeError("Requires a stopped macOS base image with a raw disk")

    with (home / ".livestage-clone.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stopped()
        with tempfile.TemporaryDirectory(prefix="livestage-", dir=home) as tmp:
            target = Path(tmp) / "vms" / name
            target.mkdir(parents=True)
            for part in ("config.json", "nvram.bin", "disk.img"):
                clone(base / part, target / part)
            stopped()
            child = dict(env, TART_HOME=tmp)
            proc = subprocess.Popen(
                [tart, "run", name, "--no-graphics", "--no-audio", "--no-clipboard", "--net-host"],
                env=child,
                stdin=subprocess.DEVNULL,
            )
            try:
                deadline = time.monotonic() + 160
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise BootExit("Disposable VM exited before login")
                    try:
                        ip = ipaddress.IPv4Address(
                            subprocess.check_output(
                                [tart, "ip", name, "--wait", "4"],
                                env=child,
                                timeout=8,
                                stderr=subprocess.DEVNULL,
                                text=True,
                            ).strip()
                        )
                        if not ip.is_private or ip.is_loopback:
                            raise ValueError("Expected a private Tart address")
                        local["LIVESTAGE_GUEST_IP"] = str(ip)
                        ready = subprocess.run(
                            [
                                "/bin/sh",
                                ssh,
                                "sysctl -n hw.model; sw_vers -productVersion; stat -f %Su /dev/console; pgrep -x Finder >/dev/null && echo ready",
                            ],
                            stdin=subprocess.DEVNULL,
                            capture_output=True,
                            env=local,
                            text=True,
                            timeout=12,
                        )
                        if (
                            ready.returncode == 0
                            and ready.stdout.strip() == "VirtualMac2,1\n15.7.7\nadmin\nready"
                        ):
                            break
                    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
                        pass
                    time.sleep(2)
                else:
                    raise TimeoutError("Guest login unavailable")
                stopped()
                subprocess.run(
                    ["/bin/sh", ssh, "mkdir ~/.livestage-new-guest"], env=local, timeout=12, check=True
                )
                yield str(ip)
                if proc.poll() is not None:
                    raise RuntimeError("Disposable VM stopped during trial")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=25)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web", action="store_true")
    parser.add_argument("--feeds", action="store_true")
    parser.add_argument("--handoff", action="store_true")
    parser.add_argument("tart", type=Path)
    parser.add_argument("home", type=Path)
    parser.add_argument("name")
    parser.add_argument("ssh", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error("Expected a benchmark command")
    with fresh(args.tart.resolve(), args.home.resolve(), args.name, args.ssh.resolve()) as ip:
        from contextlib import nullcontext

        access = nullcontext()
        if args.web or args.feeds or args.handoff:
            import runpy

            web = runpy.run_path(str(Path(__file__).with_name("web.py")))
            access = web["access"](
                ip,
                args.ssh.resolve(),
                {"HOME": str(Path.home()), "PATH": os.defpath, "LIVESTAGE_GUEST_IP": ip},
                feeds=args.feeds,
                handoff=os.environ["LIVESTAGE_CASE"][:6] if args.handoff else None,
            )
        with access:
            subprocess.run(args.command, check=True, env=dict(os.environ, LIVESTAGE_GUEST_IP=ip))
