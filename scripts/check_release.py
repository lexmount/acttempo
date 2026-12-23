"""Fail closed on ambiguous tags, unreviewed commits and mismatched package versions."""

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


def main():
    tag = os.environ["RELEASE_TAG"]
    project = tomllib.loads(Path("pyproject.toml").read_text())["project"]
    packages = tomllib.loads(Path("uv.lock").read_text())["package"]
    check_version(tag, project, packages)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"]).strip()
    if head != subprocess.check_output(["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"]).strip():
        raise ValueError("Checkout differs from the release tag")
    subprocess.run(["git", "merge-base", "--is-ancestor", "HEAD", "origin/main"], check=True)


if __name__ == "__main__":
    main()
