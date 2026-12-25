"""Check the running English Tart guest without reading personal data or changing settings."""

import argparse
import json
import subprocess
from pathlib import Path

PROFILE = Path(__file__).with_name("guest-profile.json")
PROBE = """set -eu
sw_vers -productVersion
sw_vers -buildVersion
sysctl -n hw.model hw.ncpu hw.memsize
uname -m
id -un
defaults read -g AppleLanguages | plutil -extract 0 raw -
swift -e 'import CoreGraphics;print(CGDisplayPixelsWide(CGMainDisplayID()), CGDisplayPixelsHigh(CGMainDisplayID()))'
"""


def check(profile, ssh, workspace):
    fields = ("macos", "build", "model", "cpus", "memory_bytes", "arch", "login", "language", "display_px")
    expected = {key: profile["guest"][key] for key in fields}
    command = PROBE
    if workspace:
        for app in ("Pages", "Numbers", "Keynote", "Xcode"):
            expected[app] = profile["workspace"][app]
            command += (
                f"version=$(plutil -extract CFBundleShortVersionString raw /Applications/{app}.app/Contents/Info.plist 2>/dev/null)"
                ' && echo "$version" || echo missing\n'
            )
        expected["developer_dir"] = profile["workspace"]["developer_dir"]
        command += "xcode-select -p\n"
    lines = subprocess.check_output(["sh", ssh, command], timeout=90, text=True).splitlines()
    if len(lines) != len(expected):
        raise ValueError("Unexpected SSH output. Check the guest login and Swift installation.")
    return [
        f"{key}: expected {value}, got {actual}"
        for (key, value), actual in zip(expected.items(), lines, strict=True)
        if str(value) != actual
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ssh", type=Path, help="Trusted LiveStage SSH shell wrapper")
    parser.add_argument("--workspace", action="store_true", help="Also check the four editor apps")
    args = parser.parse_args()
    errors = check(json.loads(PROFILE.read_bytes()), args.ssh, args.workspace)
    if errors:
        raise SystemExit("\n".join(errors))
    print("Guest profile matches. Check permissions and app state separately.")
