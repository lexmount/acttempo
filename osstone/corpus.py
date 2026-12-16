"""Load English instructions as data. Never execute upstream setup or grading commands."""

import hashlib
import json
import subprocess
from pathlib import Path
from uuid import UUID

EDITIONS = {
    "macosworld": (
        "showlab/macosworld",
        "e2ca8334b3765537e5c1c428ce57990248a1bb5f",
        231,
    ),
    "osworld": ("xlang-ai/OSWorld", "824274da89357f35f0be3d2dcb5c1f568c0ebf80", 368),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(root, suite):
    root = Path(root)
    repo, revision, size = EDITIONS[suite]

    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args])

    if git("rev-parse", "HEAD").decode().strip() != revision:
        raise ValueError(f"Expected {repo} at {revision}")
    if suite == "macosworld":
        files = sorted(git("ls-tree", "-r", "--name-only", "HEAD", "tasks").decode().splitlines())
    else:
        manifest = json.loads(git("show", "HEAD:evaluation_examples/test_all.json"))
        files = [
            f"evaluation_examples/examples/{family}/{uid}.json"
            for family, ids in manifest.items()
            for uid in ids
        ]
    if len(files) != size:
        raise ValueError("Wrong edition size")
    seen = set()
    for file in files:
        row = json.loads(git("show", "HEAD:" + file))
        uid = row["id"]
        if str(UUID(uid)) != uid or Path(file).stem != uid or uid in seen:
            raise ValueError(f"Invalid or duplicate task ID in {file}")
        seen.add(uid)
        text = row["task"]["en"] if suite == "macosworld" else row["instruction"]
        yield dict(
            id=uid,
            family=Path(file).parent.name,
            reference=text,
            source=digest(text.encode()),
            url=f"https://github.com/{repo}/blob/{revision}/{file}",
        )
