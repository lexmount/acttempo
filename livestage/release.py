"""Publish paired studies with Webstone's bound Yours lifecycle."""

import argparse
import hashlib
import json
import os
import re
import tempfile
import time
from http.client import IncompleteRead
from importlib.metadata import distribution
from pathlib import Path
from urllib.error import URLError

from bs4 import BeautifulSoup
from harness.artifact_auth import validate_token
from harness.record_io import file_sha256
from harness.reporting.publication import PublicationClient, package_archive
from harness.reporting.publish import BoundTrack, publish

from .catalog import EDITIONS
from .paired import build

BASE = "https://yours.lexmount.cn/artifact-site"

TITLES = EDITIONS["legacy"]["titles"]


def entry(page, language):
    """Open the selected edition directly, retaining links to both editions."""
    doc = BeautifulSoup(page, "html.parser")
    if doc.html["lang"] != language:
        raise ValueError("Wrong edition")
    for tag in doc.select("[href],[src]"):
        key = "href" if tag.has_attr("href") else "src"
        url = tag[key]
        if not url.startswith(("https://", "#")):
            tag[key] = url[3:] if url.startswith("../") else language + "/" + url
    return str(doc)


class YoursClient(PublicationClient):
    """Retry transient errors only on idempotent reads of stored evidence."""

    def request(self, base, path, data=None, content_type=None, **kwargs):
        if base != BASE:
            raise ValueError("Unexpected service base")
        read = data is None and kwargs.get("method") in (None, "GET")
        for attempt in range(8):
            try:
                response = super().request(base, path, data, content_type, **kwargs)
            except (TimeoutError, ConnectionError, IncompleteRead, URLError):
                if not read or attempt == 7:
                    raise
                delay = 1
            else:
                if not read or attempt == 7 or response[0] not in {429, 500, 502, 503, 504}:
                    return response
                delay = response[2].get("Retry-After", "1")
                if not str(delay).isdigit():
                    return response
            time.sleep(max(int(delay), min(2**attempt, 30)))


def titles(edition):
    if edition in (None, "standalone-1", "legacy"):
        return TITLES
    return EDITIONS[edition]["titles"]


def track(folder, language):
    profile = folder / "profile.json"
    archive = folder / "report.zip"
    proof = folder / "attestation.json"

    edition = json.loads(proof.read_bytes()).get("edition") if proof.exists() else None
    title = titles(edition)[language]

    def validate():
        config = json.loads(profile.read_bytes())
        record = json.loads(proof.read_bytes())
        if (
            config["publication"]["base_url"] != BASE
            or config["language"] != language
            or record["language"] != language
            or record["profile_sha256"] != file_sha256(profile)
            or record["archive_sha256"] != file_sha256(archive)
        ):
            raise ValueError("Changed publication target or package")

    def preview(status, body):
        if (
            status != 200
            or f'lang="{language}"'.encode() not in body
            or b'data-page-role="home"' not in body
        ):
            raise ValueError("Unexpected public report")

    return BoundTrack(
        label="LiveStage",
        default_title=title,
        archive=archive,
        attestation=proof,
        profile=profile,
        receipt=folder / "receipt.json",
        operation_journal=folder / "operation.json",
        binding_journal=folder / "binding.json",
        inputs=(proof, profile),
        operation_prefix="livestage-",
        operation_schema="livestage_operation/1",
        binding_schema="livestage_binding/1",
        version_field="versionId",
        client=YoursClient("LiveStage/1", return_http_errors=True),
        public_client=YoursClient("LiveStage/1", timeout=60),
        upload_boundary="----livestage",
        upload_filename="livestage.zip",
        validate_package=validate,
        check_preview=preview,
        receipt_required=True,
        update_title=True,
    )


def installed_notice(name):
    metadata = distribution("livestage")
    return metadata.read_text("licenses/" + name) or metadata.read_text(name)


def check_subset(records):
    keys = sorted(r["task_id"] for r in records if r["coverage"] == "paired")
    if (
        len(records) != 231 or len(keys) != 217
        or any(r["coverage"] not in ("paired","unmeasured") for r in records)
        or hashlib.sha256("\n".join(keys).encode()).hexdigest()
        != "bcc23a551b912b8b17359a79c1d22e121538b8b9e5d6bcf5358250e882bcad8c"
    ):
        raise ValueError("Expected the reviewed macOSWorld subset of 217 paired tasks")


def package(source, folder, language, *, subset=False):
    data = json.loads(source.read_bytes())
    edition = data.get("edition", "standalone-1") if isinstance(data, dict) else "legacy"
    if edition == "macosworld-1":
        from .desktop_overview import flat, require_paired, rows

        (check_subset if subset else require_paired)([flat(r) for r in rows(data)])
    elif subset:
        raise ValueError("The paired subset applies only to macOSWorld")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    release = track(folder, language)
    if release.operation_journal.exists() or release.binding_journal.exists():
        raise ValueError("Resume unfinished publication before rebuilding")
    if release.receipt.exists() and not json.loads(release.receipt.read_bytes()).get("verified"):
        raise ValueError("Resume unverified publication first")
    if subset:
        edition = "macosworld-217"
    title = titles(edition)[language]
    if release.profile.exists():
        profile = json.loads(release.profile.read_bytes())
        target = profile["publication"]
        if target["title"] != title:
            # Only the brand suffix may change on a verified, bound edition.
            stem, _, brand = title.rpartition(" · ")
            receipt = json.loads(release.receipt.read_bytes()) if release.receipt.exists() else {}
            if (
                brand != "LiveStage"
                or target["title"].rpartition(" · ")[0] != stem
                or receipt.get("title") != target["title"]
                or not target.get("site_slug")
                or receipt["slug"] != target["site_slug"]
                or receipt["share_url"] != target["share_url"]
                or receipt["versionId"] != target["expected_version"]
                or json.loads(release.attestation.read_bytes())["edition"] != edition
                or receipt["archive_sha256"] != file_sha256(release.archive)
            ):
                raise ValueError("Use a separate publication state for each study")
            release.validate_package()
            target["title"] = title
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write(json.dumps(profile).encode())
            Path(tmp.name).replace(release.profile)
    else:
        release.profile.write_text(
            json.dumps(
                {
                    "language": language,
                    "publication": {
                        "base_url": BASE,
                        "title": title,
                        "visibility": "public",
                    },
                }
            )
        )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "report"
        build(source, root)
        (root / "index.html").write_text(
            entry((root / language / "index.html").read_text(), language)
        )
        for name in ("NOTICE", "LICENSE"):
            checkout = Path(__file__).resolve().parents[1]
            if (checkout / "pyproject.toml").is_file():
                text = (checkout / name).read_text()
            else:
                text = installed_notice(name)
            if not text:
                raise ValueError(f"Missing LiveStage {name}")
            (root / (name + ".txt")).write_text(text)

        def check():
            if (root / language / "paired.json").read_bytes() != source.read_bytes():
                raise ValueError("Input changed during build")

        package_archive(
            root,
            release.archive,
            release.attestation,
            inputs=(release.profile, source),
            validate=check,
            attest=lambda staged: dict(
                language=language,
                profile_sha256=file_sha256(release.profile),
                archive_sha256=file_sha256(staged),
                evidence_sha256=file_sha256(source),
                edition=edition,
            ),
        )
    release.validate_package()


def metadata(state):
    item = dict(originalLanguage="en", urls={}, versions={}, evidenceSha256=None)
    editions = set()
    for lang in ["en", "zh"]:
        p = state / lang
        r = json.loads((p / "receipt.json").read_bytes())
        release = track(p, lang)
        release.validate_package()
        proof = json.loads(release.attestation.read_bytes())
        digest = proof["evidence_sha256"]
        editions.add(proof.get("edition", "legacy"))
        if (
            r["verified"] is not True
            or r["archive_sha256"] != file_sha256(release.archive)
            or r["base_url"] != BASE
            or item["evidenceSha256"] not in (None, digest)
            or r["title"] != release.default_title
            or not r["versionId"]
            or r["officialVersionId"] not in (None, r["versionId"])
        ):
            raise ValueError("Inconsistent publication receipts")
        item["evidenceSha256"] = digest
        url = r.get("share_url")
        if not isinstance(url, str) or not re.fullmatch(re.escape(BASE) + r"/[sv]/[A-Za-z0-9_-]+", url):
            raise ValueError("Invalid public Yours link")
        item["urls"][lang] = url
        item["versions"][lang] = r["versionId"]
    if len(editions) != 1:
        raise ValueError("Mismatched report editions")
    edition = editions.pop()
    spec = EDITIONS[edition]
    item.update(title=titles(edition)["en"], summary=spec["summary"], benchmarkIds=[spec["benchmark"]])
    return {"reports": {spec["key"]: item}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["package", "create", "update", "metadata"])
    parser.add_argument("language", choices=[*TITLES, "both"])
    parser.add_argument("state", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--paired-subset", action="store_true", help="Publish only the reviewed 217/231 macOSWorld edition")
    args = parser.parse_args()
    if args.mode == "metadata" and args.language == "both":
        print(json.dumps(metadata(args.state), indent=2))
        return
    if args.mode == "metadata" or args.language == "both":
        parser.error("Use both only for metadata")
    folder = args.state.resolve() / args.language
    if args.mode == "package":
        if not args.source:
            parser.error("package requires --source")
        package(args.source, folder, args.language, subset=args.paired_subset)
        return
    # Yours indexes its credentials by the SHA-256 of the full service base URL.
    token = Path.home() / ".config/yours/tokens" / hashlib.sha256(BASE.encode()).hexdigest()
    os.environ["ARTIFACT_SITE_TOKEN"] = validate_token(token.read_text().strip())
    publish(track(folder, args.language), args.mode)


if __name__ == "__main__":
    main()
