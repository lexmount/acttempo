"""Dispatch one Skydive trial to a dedicated controller over a pinned SSH connection."""

import argparse
import hashlib
import ipaddress
import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

from livestage.desktop_report import suite_info, verified_record


def dispatch(checkout, output, suite, key, ip):
    guest = ipaddress.IPv4Address(ip)
    if guest not in ipaddress.IPv4Network("192.168.128.0/17") or guest.packed[-1] != 2:
        raise ValueError("Unexpected host-only guest")
    if not re.fullmatch("[a-z]+", suite) or not re.fullmatch("[0-9a-f-]{36}", key):
        raise ValueError("Invalid inventory selector")
    edition = suite + "-1"
    _, profiles, pin = suite_info(edition)
    inventory = Path(__file__).with_name(suite + ".tsv").read_bytes()
    if hashlib.sha256(inventory).hexdigest() != pin:
        raise ValueError("Changed inventory")
    source, digest = next(
        line.split()
        for line in inventory.decode().splitlines()
        if Path(line.split()[0]).stem == key
    )
    if hashlib.sha256((checkout / source).read_bytes()).hexdigest() != digest:
        raise ValueError("Changed task")
    dest = output / "skydive" / (key + ".json")

    def verify(data):
        verified_record(json.loads(data), "skydive", key, digest, profiles, edition)

    if dest.exists():
        verify(dest.read_bytes())
        return
    # Keep the remote record until it has been retrieved. A disconnected client
    # can recover it on the next invocation without another product interaction.
    command = f"""set -eu
test "$(sysctl -n hw.model)" = VirtualMac2,1
cd "$HOME/livestage"
export LIVESTAGE_CASE={key} LIVESTAGE_FRESH=1 LIVESTAGE_GUEST_IP=127.0.0.1
result=out/results/{suite}/skydive/{key}.json
if [ ! -f "$result" ]; then
  sh scripts/desktop/run.sh out/macosworld out/results/{suite} scripts/desktop/ssh.sh {suite} skydive >&2
fi
cat "$result" """
    home = Path.home()
    data = subprocess.check_output(
        [
            "/usr/bin/ssh",
            "-T",
            "-F",
            str(home / ".ssh/livestage-controller.conf"),
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "BatchMode=yes",
            "-o",
            "ForwardAgent=no",
            "-o",
            "ExitOnForwardFailure=yes",
            "-o",
            "ConnectTimeout=10",
            "-o",
            "ServerAliveInterval=15",
            "-o",
            "ServerAliveCountMax=3",
            "-R",
            f"127.0.0.1:22022:{guest}:22",
            "livestage-controller",
            command,
        ],
        env={"HOME": str(home), "PATH": os.defpath},
        stdin=subprocess.DEVNULL,
        timeout=600,
    )
    verify(data)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=dest.parent) as tmp:
        tmp.write(data)
        tmp.flush()
        os.link(tmp.name, dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("suite")
    args = parser.parse_args()
    dispatch(
        args.checkout,
        args.output,
        args.suite,
        os.environ["LIVESTAGE_CASE"],
        os.environ["LIVESTAGE_GUEST_IP"],
    )
