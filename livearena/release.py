"""Publish paired studies with Webstone's bound Yours lifecycle."""

import argparse
import hashlib
import json
import os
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

from livearena.paired import build

BASE = "https://yours.lexmount.cn/artifact-site"
TITLES = {
    "en": "Skydive and Freefall on 130 browser tasks · LiveArena",
    "zh": "Skydive 与 Freefall 的 130 道浏览器任务对比 · LiveArena",
}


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


ACTION_TITLES = {
    "en": "When should a computer agent stop clicking? · LiveArena",
    "zh": "用户开口时，电脑代理该不该停手？ · LiveArena",
}


DESKTOP_TITLES = {
    "en": "Skydive and Freefall on 12 macOSWorld navigation tasks · LiveArena",
    "zh": "Skydive 与 Freefall 的 12 道 macOSWorld 导航题对比 · LiveArena",
}


SETTINGS_TITLES = {
    "en": "Changing system settings on a remote Mac · LiveArena",
    "zh": "远程 Mac 系统设置任务对比 · LiveArena",
}


def titles(edition):
    return {
        "action-1": ACTION_TITLES,
        "fdb-acoustic-1": {
            "en": "Measuring speech interruption on Full-Duplex-Bench · LiveArena",
            "zh": "Full-Duplex-Bench 语音打断与停声延迟 · LiveArena",
        },
        "fdb-action-1": {
            "en": "When agents stop clicking on Full-Duplex-Bench · LiveArena",
            "zh": "Full-Duplex-Bench 操作打断评测 · LiveArena",
        },
        "macosworld-217": {
            "en": "Skydive and Freefall on 217 of 231 macOSWorld tasks · LiveArena",
            "zh": "Skydive 与 Freefall 的 macOSWorld 评测 · 共同实测 217/231 题",
        },
        "macosworld-1": {
            "en": "Skydive and Freefall on macOSWorld · LiveArena",
            "zh": "Skydive 与 Freefall 的 macOSWorld 评测 · LiveArena",
        },
        "navigation-1": DESKTOP_TITLES,
        "settings-1": SETTINGS_TITLES,
        "signin-1": {"en":"Signing in to a Mac · LiveArena","zh":"登录 Mac · LiveArena"},
        "handoff-1": {"en":"Music and Notes · LiveArena","zh":"音乐与备忘录 · LiveArena"},
        "feeds-1": {"en":"Finding a stock or adding a city · LiveArena","zh":"查看股票与添加城市 · LiveArena"},
        "web-1": {"en":"From a web page to a Mac app · LiveArena","zh":"从网页到 Mac 应用 · LiveArena"},
        "sharing-1": {"en":"Sharing files, contacts and a Mac · LiveArena","zh":"共享文件、联系人和 Mac · LiveArena"},
        "authoring-1": {"en":"Writing AppleScripts and Automator workflows · LiveArena","zh":"编写 AppleScript 脚本和自动操作工作流程 · LiveArena"},
        "cold-1": {"en":"Disk images, widgets and Freeform · LiveArena","zh":"磁盘映像、小组件和无边记 · LiveArena"},
        "assets-1": {"en":"Copying notes, resizing an image and recording the screen · LiveArena","zh":"复制便笺、调整图片和录制屏幕 · LiveArena"},
        "lookup-1": {"en":"Finding files and settings on a Mac · LiveArena","zh":"在 Mac 上查找文件和设置 · LiveArena"},
        "dialogs-1": {"en":"Can a Mac agent stay on task when a dialog appears? · LiveArena","zh":"面对弹窗，桌面代理还能完成原任务吗？ · LiveArena"},
        "transfers-1": {"en":"Moving information between Mac apps · LiveArena","zh":"在 Mac 应用间传递信息 · LiveArena"},
        "quicktime-1": {"en":"Playing and editing video on a Mac · LiveArena","zh":"在 Mac 上播放和编辑视频 · LiveArena"},
        "finder-1": {
            "en": "Managing files in Finder · LiveArena",
            "zh": "用访达管理文件 · LiveArena",
        },
        "notebooks-1": {
            "en": "Editing tables, lists and existing notes on a Mac · LiveArena",
            "zh": "在 Mac 上编辑表格、清单和已有备忘录 · LiveArena",
        },
        "calculator-1": {
            "en": "Six calculations in the Mac Calculator · LiveArena",
            "zh": "用 Mac 计算器完成六道题 · LiveArena",
        },
        "dock-1": {
            "en": "Rearranging apps in the Mac Dock · LiveArena",
            "zh": "调整 Mac 程序坞里的应用 · LiveArena",
        },
        "editor-1": {
            "en": "Changing the default language and tab width in Script Editor · LiveArena",
            "zh": "更改脚本编辑器的默认语言和制表符宽度 · LiveArena",
        },
        "music-1": {
            "en": "Adjusting playback and managing playlists in Apple Music · LiveArena",
            "zh": "在 Apple Music 里调整播放设置和管理播放列表 · LiveArena",
        },
        "notes-1": {
            "en": "Writing and formatting notes on a Mac · LiveArena",
            "zh": "在 Mac 上创建备忘录并排版 · LiveArena",
        },
        "contacts-1": {
            "en": "Managing contacts and lists on a Mac · LiveArena",
            "zh": "Mac 通讯录任务对比 · LiveArena",
        },
        "reminders-1": {
            "en": "Managing reminders on a Mac · LiveArena",
            "zh": "Mac 提醒事项任务对比 · LiveArena",
        },
        "chess-1": {
            "en": "Setting up a game in Apple Chess · LiveArena",
            "zh": "Mac 国际象棋对局设置任务对比 · LiveArena",
        },
    }.get(edition, TITLES)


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
        label="LiveArena",
        default_title=title,
        archive=archive,
        attestation=proof,
        profile=profile,
        receipt=folder / "receipt.json",
        operation_journal=folder / "operation.json",
        binding_journal=folder / "binding.json",
        inputs=(proof, profile),
        operation_prefix="livearena-",
        operation_schema="livearena_operation/1",
        binding_schema="livearena_binding/1",
        version_field="versionId",
        client=YoursClient("LiveArena/1", return_http_errors=True),
        public_client=YoursClient("LiveArena/1", timeout=60),
        upload_boundary="----livearena",
        upload_filename="livearena.zip",
        validate_package=validate,
        check_preview=preview,
        receipt_required=True,
        update_title=True,
    )


def installed_notice(name):
    metadata = distribution("livearena")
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
                brand != "LiveArena"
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
                raise ValueError(f"Missing LiveArena {name}")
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
    item = dict(
        title="Skydive and Freefall on 130 browser tasks",
        summary="Compare text and speech on matched MiniWoB++ tasks, including targeted retries.",
        benchmarkIds=["miniwob"],
        originalLanguage="en",
        urls={},
        versions={},
        evidenceSha256=None,
    )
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
        item["urls"][lang] = BASE + "/s/" + r["slug"]
        item["versions"][lang] = r["versionId"]
    summaries = {
        "macosworld-217": "Compare 217 paired tasks. The remaining 14 have no scores.",
        "macosworld-1": "Compare Skydive and Freefall on 231 English macOSWorld tasks.",
        "chess-1": "Compare three Apple Chess tasks on a local macOS Sequoia guest.",
        "settings-1": "Compare 17 preference changes on a local macOS Sequoia guest.",
        "navigation-1": "Compare app and settings navigation on a local macOS Sequoia guest.",
        "signin-1": "Compare a macOSWorld login task in a disposable Mac.",
        "handoff-1": "Compare local music playback and a weather report lookup in macOSWorld.",
        "feeds-1": "Compare six macOSWorld tasks in Stocks and Weather.",
        "web-1": "Compare six macOSWorld tasks that combine browsing with native Mac apps.",
        "sharing-1": "Compare five macOSWorld tasks involving guest accounts, sharing and file management.",
        "authoring-1": "Compare seven macOSWorld tasks in Script Editor and Automator.",
        "cold-1": "Compare seven macOSWorld tasks using a fresh virtual machine for each attempt.",
        "assets-1": "Compare three macOSWorld tasks involving Stickies, an SVG and a screen recording.",
        "lookup-1": "Compare five macOSWorld tasks involving Spotlight, file search and Music settings.",
        "dialogs-1": "Compare 18 macOSWorld tasks with distracting dialogs.",
        "transfers-1": "Compare five macOSWorld tasks across Notes, Reminders and Contacts.",
        "quicktime-1": "Compare five macOSWorld tasks in QuickTime Player.",
        "finder-1": "Compare 25 file management tasks in the Mac Finder.",
        "notebooks-1": "Compare eleven macOSWorld tasks in Apple Notes, including edits to an existing article and table.",
        "calculator-1": "Compare the displayed and saved results for six macOSWorld Calculator tasks.",
        "dock-1": "Compare four macOSWorld tasks in the Mac Dock.",
        "editor-1": "Compare two macOSWorld tasks in Script Editor.",
        "music-1": "Compare four macOSWorld tasks in Apple Music, from volume to playlists.",
        "notes-1": "Compare five macOSWorld tasks in Apple Notes, from headings to checklists.",
        "contacts-1": "Compare four tasks in Apple Contacts on a local macOS Sequoia guest.",
        "reminders-1": "Compare five tasks in Apple Reminders on a local macOS Sequoia guest.",
    }
    if len(editions) == 1 and (edition := next(iter(editions))) in summaries:
        item.update(
            title=titles(edition)["en"],
            summary=summaries[edition],
            benchmarkIds=["macosworld"],
        )
        if edition == "macosworld-217":
            return {"reports": {"mac-desktop": item}}
        return {"reports": {"macosworld-" + edition.removesuffix("-1"): item}}
    if editions == {"fdb-acoustic-1"}:
        item.update(
            title=titles("fdb-acoustic-1")["en"],
            summary="Measure audio output and verified stops on 400 spoken interruptions.",
            benchmarkIds=["full-duplex-audio"],
        )
        return {"reports": {"fdb-acoustic": item}}
    if editions == {"fdb-action-1"}:
        item.update(
            title=titles("fdb-action-1")["en"],
            summary="Compare action responses to 400 cut-ins and 98 acknowledgements.",
            benchmarkIds=["full-duplex-bench"],
        )
        return {"reports": {"fdb-action": item}}
    if editions == {"action-1"}:
        item.update(
            title=ACTION_TITLES["en"],
            summary="Compare responses to 39 cut-ins and 45 acknowledgements across three caller voices.",
            benchmarkIds=["cekura"],
        )
        return {"reports": {"cekura-action": item}}
    if editions == {"standalone-1"}:
        item["summary"] = (
            "Compare 520 Chrome trials across text and speech, with scores for every matched task."
        )
        return {"reports": {"miniwob-standalone": item}}
    if editions != {"legacy"}:
        raise ValueError("Mismatched report editions")
    return {"reports": {"miniwob-v1": item}}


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
