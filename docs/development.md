# Develop LiveStage

See [CONTRIBUTING](../CONTRIBUTING.md) for the checks to run before opening a pull request.

## CLI and study adapters

Install from a checkout with `python -m pip install .` (Python 3.11+).
The installed command works outside the repository. Run `livestage --help` for
live adapters, input pairing and publication commands. Native runs still need
the worker and device setup in the [live evaluation guide](running.md).

```sh
livestage tracks
livestage snapshot ../livestage-site/results/fdb-acoustic.json
livestage report ../livestage-site/results/fdb-acoustic.json ./playback
livestage reproduce ../livestage-site ./reports
```

The [study adapters](../livestage/studies.py) validate evidence before producing
either a leaderboard snapshot or a bilingual report. Each protocol supplies a
reader, page sections and case details. The shared renderer owns navigation,
Webstone page slots, chart checks, language switches and evidence downloads.
Register a dataset in [editions.json](../livestage/editions.json). A desktop task
group needs only [its inventory, profiles and copy](../livestage/desktop_suites.json).
Keep measurements in the evidence. Add study-specific observations to
[observations.json](../livestage/observations.json) under the exact evidence SHA-256.
Changing the evidence detaches those notes and the matching example video.

## Run offline checks

Use Python 3.11 or newer. No model or API key is required.

```sh
python -m unittest discover -v
```

## Shared workflow

Install the pinned Webstone package in a Python 3.13 virtual environment to use
the scheduler, evidence encoding and report template. The [offline scoring suite](#run-offline-checks)
remains independent of Webstone.

```sh
python -m pip install -r workflow.txt
python -m unittest discover -s workflow_tests -v
```

[LiveStage's skill](../.agents/skills/livestage/SKILL.md) links to the shared benchmark
report skill. The [batch runner](../livestage/batch.py) binds each completed result
to the input bytes, recording ID, run profile and executor revision. The Cekura revision includes hashes of its adapter and batch runner plus the pinned Freefall commit. A restart reuses intact
results, retries missing recordings and rejects changed inputs. Give each run a
separate output directory with one writer. The [report layout](../livestage/report.py)
uses Webstone's page roles and declares which roles the diagnostic view omits.

## Publish a paired report

[English report](https://yours.lexmount.cn/artifact-site/s/SAbC8K40l2OR) · [中文报告](https://yours.lexmount.cn/artifact-site/s/lz1bH_UaGg8r)

Install the workflow dependencies and sign in with the Yours CLI for
`https://yours.lexmount.cn/artifact-site`. Keep the release directory private
and back it up. It holds the bindings for both stable links. Run from the
repository root with the same evidence file for both languages.

```sh
for lang in en zh; do
  python -m livestage.release package "$lang" release-state --source paired.json || exit 1
  python -m livestage.release update "$lang" release-state || exit 1
done
python -m livestage.release metadata both release-state > catalog.json
```

Use `create` only for a new report. For a new work, set its main link to
unlisted with `yours visibility <slug> unlisted` and check both links signed out.
Resume a failed publication with the same mode before repackaging. Webstone
checks the uploaded files against the archive. Copy the verified entry from
`catalog.json` into the site’s `reports/metadata.json`. Keep other entries intact.

## Software releases

Batch changes until an operator needs a new install. Website edits, docs,
tests, CI and new scores alone do not warrant a PyPI release. Deploy the
site independently and give evidence revisions their own identifiers.

| Change for an existing user | Bump |
| --- | --- |
| Existing commands or formats stop working | Major |
| New compatible command, adapter or scoring capability | Minor |
| Fix to existing behavior or installation | Patch |

In the release PR, explain the change at the top of `CHANGELOG.md` under
`## X.Y.Z (minor)` (or `major` or `patch`). Update `pyproject.toml`, run
`uv lock` and commit. Fetch tags and run `python scripts/check_release.py --plan`
on the committed candidate. It compares package files, build settings,
distribution manifests and installation requirements with the latest
software tag. Review the change and bump together. After merge and green checks, tag the reviewed main commit
`vX.Y.Z`. Never move a published tag. The designated PyPI reviewer approves
the upload after the build passes.

The tag workflow reruns Linux and macOS checks, verifies the tag against main,
the project version and the lock, builds both distributions and checks them
with Twine. PyPI Trusted Publishing uses the GitHub repository
`lexmount/livestage`, workflow `publish-pypi.yml` and environment `pypi`.
Only the upload job can request an OIDC token. After PyPI accepts the upload,
a separate job creates the GitHub Release from the existing tag and changelog.
If that step fails, retry the failed job without uploading the package again.

[Website releases](https://github.com/lexmount/livestage-site#releases)
use independent tags in `livestage-site`. A site tag triggers verification
and deployment to Cloudflare Pages. Merging to main alone publishes neither
the website nor the Python package.
