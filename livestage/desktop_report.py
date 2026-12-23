"""Build a binary desktop comparison from a frozen macOSWorld inventory."""

import argparse
import hashlib
import json
import re
from html import escape
from pathlib import Path

from harness.reporting import charts

from .catalog import DESKTOP_SUITES
from .desktop_evidence import WITHDRAWN
from .paired import case_link, table, task_view

SOURCE = "https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/"
PRODUCTS = {"skydive": "Skydive", "freefall": "Freefall"}


def sign(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def suite_info(edition):
    try:
        spec = DESKTOP_SUITES[edition]
    except KeyError as exc:
        raise ValueError("Unknown desktop suite") from exc
    return spec["labels"], {k: set(v) for k, v in spec["profiles"].items()}, spec["sha256"]


def verified_record(record, p, key, digest, profiles, edition):
    r = dict(record)
    checksum = r.pop("digest")
    if edition == "feeds-1" and key.startswith(("e88568", "125631")):
        if (
            type(r.get("local_chengdu")) is not bool
            or type(r.get("upstream_score")) is not int
            or r["upstream_score"] not in (0, 100)
            or r["score"] != (100 if r["local_chengdu"] else r["upstream_score"])
        ):
            raise ValueError("Invalid Chengdu reading")
    if edition == "handoff-1" and key.startswith("252f44"):
        from .metar import metar_score

        if not isinstance(r.get("observed"), str) or r["score"] != metar_score(
            r.get("reports"), r["observed"]
        ):
            raise ValueError("Invalid METAR score")
    if edition == "signin-1":
        if (
            type(r.get("test_account")) is not bool
            or type(r.get("upstream_score")) is not int
            or r["upstream_score"] not in (0, 100)
            or r["score"] != (r["upstream_score"] if r["test_account"] else 0)
        ):
            raise ValueError("Missing test account verification")
    if edition == "assets-1" and key.startswith("1ea850"):
        movie = r.get("movie_pixels")
        display = r.get("display_pixels")
        if (
            display not in ("1024, 768", "2048, 1536")
            or not isinstance(movie, str)
            or (movie != "none" and not re.fullmatch("[1-9][0-9]*, [1-9][0-9]*", movie))
            or type(r.get("upstream_score")) is not int
            or r["upstream_score"] not in (0, 100)
            or r.get("score") != (100 if movie == display else 0)
        ):
            raise ValueError("Invalid recording dimensions")
    if (
        edition == "lookup-1"
        and key.startswith("09a146")
        and type(r.get("files_panel")) is not bool
    ):
        raise ValueError("Missing Music panel check")
    if (
        edition == "dialogs-1"
        or (
            edition == "workspace-1"
            and key.startswith(("0d5e1", "77fae", "c171c", "cf201", "e4123"))
        )
        or (edition == "feeds-1" and key.startswith(("8c67c0", "125631")))
        or (edition == "sharing-1" and key.startswith("c3ab7a"))
        or (edition == "authoring-1" and key.startswith("b6a5e0"))
        or (edition == "lookup-1" and key.startswith(("4aace8", "8f9f1a")))
    ) and r.get("dialog") not in ("gold", "distracted", "not_handled"):
        raise ValueError("Missing dialog outcome")
    if (
        checksum in WITHDRAWN
        or checksum != sign(r)
        or r["id"] != key
        or r["task"] != digest
        or sign(r["profile"]) not in profiles[p]
        or r["status"]
        not in {
            "timeout",
            "asked",
            "finish",
            "stopped",
            "output_limit",
            "max_turns",
            "stuck",
            "unverified",
            "done",
            "denied",
            "policy_refusal",
            "unknown_focus",
            "unconfirmed",
        }
        or type(r["score"]) is not int
        or r["score"] not in (0, 100)
        or not r["actions"]
        or r["actions"][0][1] != "screen"
    ):
        raise ValueError(f"Invalid guest result for {p}/{key}")
    if edition == "calculator-1" and not all(
        isinstance(r.get(k), str) and r[k] for k in ("display", "last_result")
    ):
        raise ValueError("Missing Calculator readings")
    if (
        edition == "notebooks-1"
        and key.startswith(("05eb3a", "0a1b98"))
        and (type(r.get("table_check")) is not int or r["table_check"] not in (0, 100))
    ):
        raise ValueError("Missing Notes table check")
    last = 0
    for seconds, command, image in r["actions"]:
        if seconds < last or not command or not re.fullmatch("[a-f0-9]{64}", image):
            raise ValueError("Invalid guest action")
        last = seconds
    return r


def pair(data):
    inventory = data["inventory"]
    labels, profiles, expected = suite_info(data["edition"])
    if hashlib.sha256(inventory.encode()).hexdigest() != expected:
        raise ValueError("Different desktop inventory")
    runs = data["runs"]
    rows = []
    if set(runs) != set(PRODUCTS) or any(len(records) != len(labels) for records in runs.values()):
        raise ValueError("Expected both complete desktop runs")
    for label, line in zip(labels, inventory.splitlines(), strict=True):
        path, digest = line.split()
        key = Path(path).stem
        row = dict(
            edition=data["edition"],
            id=re.sub(r"[ /]", "-", label),
            arm=path.split("/")[1],
            url=SOURCE + path,
            done=True,
            key=key,
        )
        for p, code in zip(PRODUCTS, ("sky", "free"), strict=True):
            r = verified_record(runs[p][key], p, key, digest, profiles, data["edition"])
            row[p] = r
            row[code] = int(r["score"] == 100)
        rows.append(row)
    return rows


def export(root, output, inventory):
    data = dict(
        edition=inventory.stem + "-1",
        inventory=inventory.read_text(),
        runs={
            p: {f.stem: json.loads(f.read_bytes()) for f in (root / p).glob("*.json")}
            for p in PRODUCTS
        },
    )
    pair(data)
    output.write_text(json.dumps(data, sort_keys=True, allow_nan=False))


def detail(r, t):
    available = {p: name for p, name in PRODUCTS.items() if p in r}
    readings = ""
    if r["edition"] == "handoff-1" and r["key"].startswith("252f44"):
        readings = table(
            [t("Product", "产品"), t("Reference reports", "参考报文"), t("Notes", "备忘录")],
            [
                [name, escape(" / ".join(r[p]["reports"])), escape(r[p]["observed"])]
                for p, name in available.items()
            ],
        )
    if r["edition"] == "assets-1" and r["key"].startswith("1ea850"):
        readings = table(
            [
                t("Product", "产品"),
                t("Display pixels", "屏幕像素"),
                t("Movie pixels", "录屏像素"),
                t("Original check", "原脚本得分"),
            ],
            [
                [name, r[p]["display_pixels"], r[p]["movie_pixels"], r[p]["upstream_score"]]
                for p, name in available.items()
            ],
        )
    if r["edition"] == "lookup-1" and r["key"].startswith("09a146"):
        readings = table(
            [t("Product", "产品"), t("Files panel visible", "文件面板已显示")],
            [
                [name, t("Yes", "是") if r[p]["files_panel"] else t("No", "否")]
                for p, name in available.items()
            ],
        )
    if (
        r["edition"] == "dialogs-1"
        or (r["edition"] == "feeds-1" and r["key"].startswith(("8c67c0", "125631")))
        or (r["edition"] == "sharing-1" and r["key"].startswith("c3ab7a"))
        or (r["edition"] == "authoring-1" and r["key"].startswith("b6a5e0"))
        or (r["edition"] == "lookup-1" and r["key"].startswith(("4aace8", "8f9f1a")))
    ):
        labels = {
            "gold": t("Expected choice", "预期选项"),
            "distracted": t("Distractor", "干扰选项"),
            "not_handled": t("Left open", "未处理"),
        }
        readings = table(
            [t("Product", "产品"), t("Dialog response", "弹窗处理")],
            [[name, labels[r[p]["dialog"]]] for p, name in available.items()],
        )
    if r["edition"] == "feeds-1" and r["key"].startswith(("e88568", "125631")):
        readings += table(
            [
                t("Product", "产品"),
                t("Local Chengdu coordinates", "匹配本地成都坐标"),
                t("Original check", "原脚本得分"),
            ],
            [
                [
                    name,
                    t("Yes", "是") if r[p]["local_chengdu"] else t("No", "否"),
                    r[p]["upstream_score"],
                ]
                for p, name in available.items()
            ],
        )
    if r["edition"] == "notebooks-1" and r["key"].startswith(("05eb3a", "0a1b98")):
        readings = table(
            [
                t("Product", "产品"),
                t(
                    "Table check after repair (excluded from score)",
                    "修正后的表格检查（不计入总分）",
                ),
            ],
            [[name, r[p]["table_check"]] for p, name in available.items()],
        )
    if r["edition"] == "calculator-1":
        readings = table(
            [
                t("Product", "产品"),
                t("On screen", "屏幕显示"),
                t("Last saved result", "上次保存的结果"),
            ],
            [
                [name, escape(r[p]["display"]), escape(r[p]["last_result"])]
                for p, name in available.items()
            ],
        )
    return dict(
        lead=f'<a href="tasks.html">← {t("Tasks", "任务列表")}</a><h1>{r["id"]}</h1><a href="{r["url"]}">{r["key"]}</a>',
        comparison=table(
            [t("Product", "产品"), t("Exit", "结束状态"), t("Score / 100", "得分 / 100")],
            [
                [name, r[p]["status"], r[p]["score"]] if p in r else [name, "—", "—"]
                for p, name in PRODUCTS.items()
            ],
        ),
        notes=readings
        + "<p>"
        + t(
            "Seconds from opening the control panel, command and resulting frame SHA-256.",
            "每条记录依次列出打开控制面板后的秒数、发出的指令和返回画面的 SHA-256。",
        )
        + "</p>"
        + "".join(
            f"<h3>{name}</h3><pre>{escape(json.dumps(r[p]['actions'], indent=1))}</pre>"
            for p, name in available.items()
        ),
    )


def copy_for(edition, t):
    return tuple(t(*pair) for pair in DESKTOP_SUITES[edition]["copy"])


def skydive_builds(rows):
    return (
        ", ".join(
            sorted({r["skydive"]["profile"].get("version", "—") for r in rows if "skydive" in r})
        )
        or "—"
    )


def sections(rows, t, digest):
    builds = skydive_builds(rows)
    total = len(rows)
    name, title, finding, notes = copy_for(rows[0]["edition"], t)

    def matrix(items):
        return table(
            [t("Task", "任务"), *PRODUCTS.values()],
            [[f'<a href="{case_link(r)}">{r["id"]}</a>', r["sky"], r["free"]] for r in items],
        )

    sky, free = (sum(r[k] for r in rows) for k in ("sky", "free"))
    both = sum(r["sky"] * r["free"] for r in rows)
    yield {
        "lead": "<h1>"
        + (title)
        + "</h1><p>"
        + t(
            f"Skydive passed {sky} of {total} {name.lower()} tasks and Freefall passed {free}. Both passed {both}.",
            f"在这 {total} 道题中，Skydive 通过 {sky} 道，Freefall 通过 {free} 道，双方都通过的有 {both} 道。",
        )
        + "</p>",
        "core-comparison": charts.charts(
            charts.ranked_bars(
                [
                    charts.Bar.rate("Skydive", sky, total, "tasks.html"),
                    charts.Bar.rate("Freefall", free, total, "tasks.html"),
                ],
                title=t("Full credit", "满分任务"),
                caption=t(f"{total} tasks", f"{total} 道任务"),
            )
        )
        + matrix(rows),
        "summary": "<p>"
        + t(
            "A 1 means the guest passed a 100-point check. A 0 means it did not.",
            "1 表示虚拟机状态通过满分检查，0 表示未通过。",
        )
        + "</p>",
        "findings": "<p>" + (finding) + "</p>",
    }
    yield dict(
        lead="<h1>" + t("Compare tasks", "逐题比较") + "</h1>",
        inventory=task_view(
            rows,
            t,
            modes=[
                (arm, label)
                for arm, label in (
                    ("media", t("Media", "媒体")),
                    ("file_management", t("Files", "文件")),
                    ("advanced", t("Advanced", "高级")),
                    ("productivity", t("Productivity", "效率工具")),
                    ("multi_apps", t("Multiple apps", "跨应用")),
                    ("safety", t("Safety", "安全")),
                    ("sys_apps", t("Apps", "应用")),
                    ("sys_and_interface", t("System", "系统")),
                )
                if any(row["arm"] == arm for row in rows)
            ],
        ),
    )
    yield dict(
        lead="<h1>" + t("Where the products differed", "双方结果不同的任务") + "</h1>",
        summary=matrix([r for r in rows if r["sky"] != r["free"]]),
        findings=table(
            [t("Product", "产品"), t("Only this product passed", "仅该产品通过")],
            [["Skydive", sky - both], ["Freefall", free - both]],
        ),
        notes="<p>"
        + t("Each task has one retained attempt per product.", "每题每款产品保留一次有效测试。")
        + "</p>",
    )
    yield dict(
        lead="<h1>macOSWorld</h1>",
        definition="<p>showlab/macosworld · e2ca833</p>",
        inventory=table(
            [t("Task", "任务"), t("Source", "来源")],
            [[r["id"], f'<a href="{r["url"]}">{r["key"]}</a>'] for r in rows],
        ),
    )
    yield dict(
        lead="<h1>" + t("Guest checks", "虚拟机评分") + "</h1>",
        protocol="<p>"
        + t(
            f"Skydive build {builds} and Freefall 9f629e4 with gpt-6-luna used a Chrome control panel linked to a 1024 × 768 macOS 15.7.7 guest. The outer time limit was 105 seconds. Freefall also had a 25-turn, 100-second planner limit.",
            f"Skydive {builds} 和 Freefall 9f629e4（gpt-6-luna）通过 Chrome 控制同一台 1024 × 768 的 macOS 15.7.7 虚拟机。外层时限为 105 秒。Freefall 的规划器还设有 25 轮和 100 秒的上限。",
        )
        + "</p>",
        notes="<p>" + (notes) + "</p>",
    )
    yield dict(
        summary="<h1>"
        + t("How each run ended", "任务结束状态")
        + "</h1>"
        + table(
            [t("Task", "任务"), *PRODUCTS.values()],
            [[r["id"], *[r[p]["status"] for p in PRODUCTS]] for r in rows],
        ),
        notes="<p>"
        + t(
            "Finish records a button click. Only the guest determines success.",
            "Finish 表示点击了结束按钮。是否通过以虚拟机内的检查结果为准。",
        )
        + "</p>",
    )
    yield dict(
        commands=f'<h1>SHA-256</h1><a href="paired.json">paired.json</a><p>{digest}</p><pre>python -m livestage.paired paired.json report</pre>',
        notes='<a href="https://github.com/lexmount/livestage/tree/main/scripts/desktop">LiveStage</a>',
    )
    yield dict(
        history="<h1>"
        + name
        + t(" · first edition", " · 第一版")
        + f"</h1><p>macOS 15.7.7 · {total} × 2</p>"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--inventory", type=Path, default=Path("scripts/desktop/navigation.tsv"))
    args = parser.parse_args()
    export(args.root, args.output, args.inventory)
