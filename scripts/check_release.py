"""Fail closed on ambiguous tags, unreviewed commits and mismatched package versions."""

import argparse
import os
import re
import subprocess
import tomllib
from pathlib import Path


def check_version(tag, project, packages):
    version = project["version"]
    locked = [p["version"] for p in packages if p["name"] == "livestage"]
    if (
        not re.fullmatch(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", tag)
        or project["name"] != "livestage"
        or tag != f"v{version}"
        or locked != [version]
    ):
        raise ValueError("Require a vMAJOR.MINOR.PATCH tag matching pyproject.toml and uv.lock")


def previous_version(tags):
    versions = [
        tuple(map(int, tag[1:].split(".")))
        for tag in tags
        if re.fullmatch(r"v(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}", tag)
    ]
    if not versions:
        raise ValueError("Fetch release tags before planning a release")
    return max(versions)


def check_plan(previous, version, notes, changed):
    major, minor, patch = previous
    expected = {
        "major": f"{major + 1}.0.0",
        "minor": f"{major}.{minor + 1}.0",
        "patch": f"{major}.{minor}.{patch + 1}",
    }
    entry = re.split(r"^## ", notes, flags=re.MULTILINE, maxsplit=2)
    if len(entry) < 2:
        raise ValueError("Add a release entry in CHANGELOG.md")
    heading, _, reason = entry[1].partition("\n")
    if not reason.strip() or not any(
        version == number and heading == f"{number} ({kind})" for kind, number in expected.items()
    ):
        raise ValueError(f"Describe the user-visible change and select the next version {expected}")
    if not changed:
        raise ValueError("No package or runtime dependency changes since the last release")


def runtime_settings(project):
    return {
        key: project.get(key)
        for key in (
            "requires-python",
            "dependencies",
            "optional-dependencies",
            "scripts",
            "entry-points",
        )
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", action="store_true", help="Check before tagging")
    args = parser.parse_args()
    project = tomllib.loads(Path("pyproject.toml").read_text())["project"]
    packages = tomllib.loads(Path("uv.lock").read_text())["package"]
    version = project["version"]
    tag = f"v{version}" if args.plan else os.environ["RELEASE_TAG"]
    check_version(tag, project, packages)
    tags = subprocess.check_output(["git", "tag", "--list", "v*"], text=True).splitlines()
    previous = previous_version(t for t in tags if args.plan or t != tag)
    base = "v" + ".".join(map(str, previous))
    subprocess.run(["git", "merge-base", "--is-ancestor", base, "HEAD"], check=True)
    old = tomllib.loads(
        subprocess.check_output(["git", "show", f"{base}:pyproject.toml"], text=True)
    )["project"]
    files = subprocess.check_output(["git", "diff", "--name-only", base, "HEAD", "--", "livestage"])
    changed = bool(files) or runtime_settings(old) != runtime_settings(project)
    check_plan(previous, version, Path("CHANGELOG.md").read_text(), changed)
    print(f"{base} -> {tag}")
    if args.plan:
        return
    head = subprocess.check_output(["git", "rev-parse", "HEAD"]).strip()
    if head != subprocess.check_output(["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"]).strip():
        raise ValueError("Checkout differs from the release tag")
    subprocess.run(["git", "merge-base", "--is-ancestor", "HEAD", "origin/main"], check=True)


if __name__ == "__main__":
    main()
