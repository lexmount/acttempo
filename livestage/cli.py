"""Run an evaluation, inspect evidence or generate and publish reports."""

import argparse
import json
import runpy
import sys
from importlib.metadata import version
from pathlib import Path

from .catalog import EDITIONS

# Only load a product adapter when its command is requested.
COMMANDS = {
    "osworld-plan": ("osworld", "Verify the pinned OSWorld v2.1 task inventory"),
    "osworld-compare": ("osworld_compare", "Compare synchronized private OSWorld recordings"),
    "osworld-export": ("osworld_results", "Export a complete paired OSWorld v2.1 cohort"),
    "games": ("game_live", "Run Game Bench in Chrome with Skydive"),
    "browser": ("browser_live", "Run a MiniWoB++ browser trial"),
    "interruption": ("interruption", "Run Cekura or Full-Duplex action trials"),
    "playback": ("playback", "Capture or score speech playback"),
    "collect": ("collect", "Record speech inputs for a suite"),
    "recognition": ("__main__", "Score saved speech recognition outputs"),
    "pair-browser": ("cohort", "Validate and pair browser trials"),
    "pair-audio": ("acoustic_pair", "Pair playback measurements"),
    "recordings": ("recordings", "Export the recording inventory"),
    "report": ("paired", "Build a bilingual report from evidence"),
    "reproduce": ("reproduce", "Rebuild the frozen published comparison"),
    "release": ("release", "Package, publish or verify report receipts"),
}


def main():
    parser = argparse.ArgumentParser(prog="livestage", description=__doc__)
    parser.add_argument("--version", action="version", version=version("livestage"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tracks", help="List supported evidence editions as JSON")
    snapshot = commands.add_parser("snapshot", help="Validate evidence and export leaderboard data")
    snapshot.add_argument("files", nargs="+", type=Path)
    for key, (_, help_text) in COMMANDS.items():
        commands.add_parser(key, add_help=False, help=help_text)
    if sys.argv[1:2] and sys.argv[1] in COMMANDS:
        key = sys.argv[1]
        sys.argv[:2] = ["livestage " + key]
        runpy.run_module("livestage." + COMMANDS[key][0], run_name="__main__")
        return
    args = parser.parse_args()
    if args.command == "tracks":
        print(json.dumps(EDITIONS, ensure_ascii=False, indent=2))
    else:
        from .studies import snapshots

        print(json.dumps(snapshots(args.files), ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
