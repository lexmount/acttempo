"""Run independent audio replays with Webstone's scheduler and evidence format."""

from pathlib import Path

from harness.benchmark_execution import ExecutionPolicy, Job, run_jobs
from harness.record_io import canonical_json_sha256, file_sha256, read_json, write_json


def replay(inputs, output, profile, execute, *, revision, workers):
    """Reuse only intact results bound to the same recording and run profile."""
    if not isinstance(revision, str) or not revision.strip():
        raise ValueError("An executor revision is required")
    if not inputs or not profile:
        raise ValueError("Specify a nonempty recording inventory and profile")
    policy = ExecutionPolicy.from_dict(
        {
            "purpose": "quality",
            "max_in_flight": workers,
            "serial_reason": "Single connection budget",
            "resources": {
                "connection": {"capacity": workers, "reason": "Provider connection budget"}
            },
        }
    )
    folder = Path(output)
    folder.mkdir(parents=True, exist_ok=True)
    jobs, results, bindings = [], {}, {}
    for key, path in inputs.items():
        if not key or not key.isascii() or not key.replace("-", "").replace("_", "").isalnum():
            raise ValueError("Expected a recording ID")
        bindings[key] = canonical_json_sha256(
            [revision, profile, key, file_sha256(path)], allow_nan=False
        )
        dest = folder / f"{key}.json"
        if dest.exists():
            row = read_json(dest)
            digest = row.pop("digest")
            if (
                row.get("revision") != revision
                or row["binding"] != bindings[key]
                or canonical_json_sha256(row, allow_nan=False) != digest
            ):
                raise ValueError(f"Stale or damaged evidence for {key}")
            results[key] = row["result"]
        else:
            jobs.append(Job(key, ("connection",), path))

    def commit(job, result, error):
        if error:
            raise error
        if not isinstance(result, dict) or not result:
            raise ValueError("Missing trial evidence")
        if (
            canonical_json_sha256([revision, profile, job.key, file_sha256(job.payload)])
            != bindings[job.key]
        ):
            raise ValueError("Input changed during replay")
        row = {"revision": revision, "binding": bindings[job.key], "result": result}
        row["digest"] = canonical_json_sha256(row, allow_nan=False)
        tmp = folder / f"{job.key}.tmp"
        write_json(tmp, row)
        tmp.replace(folder / f"{job.key}.json")
        results[job.key] = result

    if jobs:
        run_jobs(jobs, execute, commit, policy)
    if results.keys() != inputs.keys():
        raise RuntimeError("Incomplete replay")
    return {key: results[key] for key in inputs}
