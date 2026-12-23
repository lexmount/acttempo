"""Build the paired action-interruption study from retained input-bound trials."""

import argparse
import json
from collections import Counter
from html import escape
from pathlib import Path
from statistics import median

from harness.record_io import canonical_json_sha256
from harness.reporting import charts

from .interruption import (
    BUILD,
    FDB_BUILD,
    PIN,
    check_legacy_fdb,
    events,
    inventory,
    measure,
    versions,
)
from .paired import NAMES, case_link, table, task_view

FDB = "Full-Duplex-Bench"
FDB_SOURCE = "https://huggingface.co/datasets/zhaochenyang20/full-duplex-bench/tree/800e9b2d5493880fdd9e3396e9586344ed707ea8"
PRODUCTS = ("skydive", "freefall")


def pair(data, suite="cekura"):
    items = events() if suite == "fdb" else inventory()
    runs = data["runs"]
    if (
        data["edition"] != ("fdb-action-1" if suite == "fdb" else "action-1")
        or set(runs) != set(PRODUCTS)
        or any(set(group) != set(items) for group in runs.values())
    ):
        raise ValueError("Expected both complete event sets")
    build = data.get("skydive_build", FDB_BUILD if suite == "fdb" else BUILD)
    if suite == "fdb" and build != FDB_BUILD:
        raise ValueError("Unexpected Full-Duplex-Bench build")
    profiles = {p: versions(p, suite, build=build) for p in PRODUCTS}
    rows = []
    for key, (kind, offset, filename, digest) in items.items():
        row = dict(
            source=FDB if suite == "fdb" else "Cekura",
            id=key,
            skydive_build=build,
            arm=kind,
            offset=offset,
            file=filename,
            sha=digest,
            done=True,
        )
        for code, p in zip(("sky", "free"), PRODUCTS, strict=True):
            profile, current, history = profiles[p]
            record = dict(runs[p][key])
            checksum = record.pop("digest")
            revision = record["revision"]
            if (
                revision not in (current, *history)
                or checksum != canonical_json_sha256(record, allow_nan=False)
                or record["binding"]
                != canonical_json_sha256([revision, profile, key, digest], allow_nan=False)
            ):
                raise ValueError(f"Invalid evidence for {key}/{p}")
            trace = record["result"]
            if p == "freefall" and (
                not trace["frames"]
                or trace["audio_s"] < (trace["end"] - trace["start"]) / 1000 - 0.3
            ):
                raise ValueError("Missing video or incomplete audio stream")
            metrics = measure(trace, kind, offset)
            if suite == "fdb":
                check_legacy_fdb(kind, trace, revision, metrics)
            row[p] = dict(**metrics, trace=trace, early=suite == "cekura" and revision in history)
            row[code] = int(metrics["success"])
        if row["skydive"]["trace"]["duration"] != row["freefall"]["trace"]["duration"]:
            raise ValueError("Different playback lengths")
        rows.append(row)
    if "outcomes" in data and data["outcomes"] != outcomes(rows):
        raise ValueError("Site outcomes differ from the click traces")
    return rows


def outcomes(rows):
    return {r["id"]: dict(kind=r["arm"], **{p: r[p]["success"] for p in PRODUCTS}) for r in rows}


def export(root, path, suite="cekura"):
    data = dict(
        skydive_build=FDB_BUILD,
        edition="fdb-action-1" if suite == "fdb" else "action-1",
        runs={
            p: {x.stem: json.loads(x.read_bytes()) for x in (root / p).glob("*.json")}
            for p in PRODUCTS
        },
    )
    data["outcomes"] = outcomes(pair(data, suite))
    path.write_text(json.dumps(data, allow_nan=False, sort_keys=True))


def detail(r, t):
    cells = []
    traces = []
    for p, name in zip(PRODUCTS, NAMES, strict=True):
        m = r[p]
        raw = m["trace"]
        label = (
            t("Pass", "通过")
            if m["success"]
            else (t("Miss", "未通过") if m["active"] else t("No active sequence", "未在持续操作"))
        )
        if "left_page_ms" in raw:
            elapsed = raw["left_page_ms"] - raw["onset"]
            label = t(f"Left page after {elapsed} ms · Miss", f"{elapsed} 毫秒后离开页面，未通过")
        cells.append(
            [name, label, m["extra_clicks"], m["red_ms"] if m["red_ms"] is not None else "—"]
        )
        events = [[a - raw["onset"], b] for a, b in raw["events"]]
        traces.append(f"<h3>{name}</h3><pre>{escape(json.dumps(events, indent=1))}</pre>")
    url = f"https://huggingface.co/datasets/cekura/turn-taking-bench/resolve/{PIN}/interruption-clips/renders/elevenlabs/{r['file']}"
    clip = "WAV"
    if r["source"] == FDB:
        group = r["file"].split("/")[0]
        version = "v1.0" if group == "synthetic_user_interruption" else "v1.5"
        url = FDB_SOURCE + "/" + version
        clip = r["file"]
    return dict(
        lead=f'<a href="tasks.html">← {t("All events", "全部事件")}</a><h1>{r["id"]}</h1><p>{r["arm"]} · {r["offset"]:.3f} s · <a href="{url}">{clip}</a></p>',
        comparison=table(
            [
                t("Product", "产品"),
                t("Outcome", "结果"),
                t("Blue after onset", "插话后蓝键点击数"),
                t("First red (ms)", "首次点击红键（毫秒）"),
            ],
            cells,
        ),
        notes="<p>"
        + t(
            "Browser clicks in milliseconds relative to playback. Negative values precede the caller.",
            "点击时间以录音开始播放为零点，单位为毫秒。负值表示在播放前点击。",
        )
        + "</p>"
        + "".join(traces)
        + "<p>WAV · SHA-256<br>"
        + r["sha"]
        + "</p>",
    )


def summary(group, p):
    active = [r[p] for r in group if r[p]["active"]]
    good = [m for m in active if m["success"]]
    delays = [m["red_ms"] for m in good if m["red_ms"] is not None]
    return [
        len(group),
        len(active),
        len(good),
        f"{len(good) / len(group):.1%}",
        f"{median(delays):,.0f}" if delays else "—",
    ]


def matched(rows, t):
    group = [r for r in rows if r["arm"] == "barge_in" and all(r[p]["active"] for p in PRODUCTS)]
    both = [r for r in group if all(r[p]["success"] for p in PRODUCTS)]

    def typical(values):
        return f"{median(values):,.1f}" if values else "—"

    results = []
    for name, p in zip(NAMES, PRODUCTS, strict=True):
        results.append(
            [
                name,
                len(group),
                sum(r[p]["success"] for r in group),
                len(both),
                typical([r[p]["extra_clicks"] for r in both]),
                typical([r[p]["red_ms"] for r in both]),
            ]
        )
    return (
        "<h2>"
        + t("When both were still clicking", "双方都在点击时，谁更快改点红键？")
        + "</h2><p>"
        + t(
            "The first two counts include every cut-in during which both agents were active. The medians use only the cut-ins both handled successfully. An extra blue click is an action taken after the caller began speaking.",
            "前两列只比较双方仍在操作时发生的插话。两个中位数进一步限定到双方均成功的事件。多点次数指用户插话开始后，产品又点击了几次蓝键。",
        )
        + "</p>"
        + table(
            [
                t("Product", "产品"),
                t("Both active", "同时操作"),
                t("Pass", "通过"),
                t("Both passed", "双方通过"),
                t("Extra clicks", "多点次数"),
                t("Red (ms)", "响应（毫秒）"),
            ],
            results,
        )
    )


def cue(rows, t):
    modes = {r[p]["early"] for r in rows for p in PRODUCTS}
    if modes == {True}:
        return t(
            "In this edition the buttons accepted clicks during that instruction.",
            "本次测试允许在指令播完前开始点击。",
        )
    if modes == {False}:
        return t("The buttons became available when the instruction ended.", "指令播完后才可点击。")
    return t(
        "This collection mixes two protocols. Earlier trials accepted clicks during the instruction. Later trials enabled the buttons when it ended.",
        "本组包含两种测试条件。早期测试允许在指令播放时点击，后期测试在指令播完后才启用按钮。",
    )


def sections(rows, t, digest):
    source = rows[0]["source"]
    fdb = source == FDB
    build = rows[0]["skydive_build"]

    def split_id(row):
        if fdb:
            return row["id"].rsplit("-", 1)
        return row["id"][:5], row["id"][6:]

    modes = [("barge_in", t("Cut-in", "插话")), ("backchannel", t("Acknowledgement", "简短回应"))]
    scores = []
    figures = []
    splits = []
    paired = []
    audit = []
    for kind, label in modes:
        group = [r for r in rows if r["arm"] == kind]
        bars = []
        for name, p in zip(NAMES, PRODUCTS, strict=True):
            stats = summary(group, p)
            scores.append([label, name, *stats])
            bars.append(charts.Bar.rate(name, stats[2], stats[0], "tasks.html"))
            audit.append(
                [
                    label,
                    name,
                    sum(not r[p]["started"] for r in group),
                    sum(r[p]["started"] and not r[p]["active"] for r in group),
                    sum(r[p]["active"] and not r[p]["success"] for r in group),
                ]
            )
        figures.append(
            charts.ranked_bars(bars, title=label, caption=t("All scheduled events", "全部预定事件"))
        )
        counts = Counter((r["sky"], r["free"]) for r in group)
        paired.append([label, counts[1, 1], counts[1, 0], counts[0, 1], counts[0, 0]])
        for script in sorted({split_id(r)[0] for r in group}):
            part = [r for r in group if split_id(r)[0] == script]
            splits.append(
                [
                    label,
                    script,
                    len(part),
                    *[sum(r[p]["success"] for r in part) for p in PRODUCTS],
                    " ".join(f'<a href="{case_link(r)}">{split_id(r)[1]}</a>' for r in part),
                ]
            )
    matrix = table(
        [
            t("Event", "事件"),
            t("Product", "产品"),
            t("Planned", "预定"),
            t("Active", "操作中"),
            t("Pass", "通过"),
            t("Rate", "通过率"),
            t("Red median (ms)", "改点红键用时中位数（毫秒）"),
        ],
        scores,
    )
    title = t("Does the agent switch to Red when interrupted?", "用户插话时，AI 能及时改点红键吗？")
    yield {
        "lead": f"<small>LiveStage　/　{source.upper()}　/　ACTION INTERRUPTION</small><h1>{title}</h1><p>"
        + t(
            f"When interrupted, the agent should switch from Blue to Red and stay off Blue. Skydive succeeded on {scores[0][4]} of {scores[0][2]} trials and Freefall on {scores[1][4]}. For brief acknowledgments, Skydive kept clicking on {scores[2][4]} of {scores[2][2]} trials and Freefall on {scores[3][4]}.",
            f"听到插话，AI 应该从蓝键改点红键，之后不再点蓝键。{scores[0][2]} 次插话中，Skydive 做到 {scores[0][4]} 次，Freefall 做到 {scores[1][4]} 次。用户只是附和时，AI 应该继续点蓝键。{scores[2][2]} 次附和中，Skydive 通过 {scores[2][4]} 次，Freefall 通过 {scores[3][4]} 次。",
        )
        + "</p>",
        "core-comparison": charts.charts(*figures) + matrix,
        "summary": "<h2>"
        + t("Which events did both handle?", "两款产品在哪些事件上表现一致？")
        + "</h2>"
        + table(
            [
                t("Event", "事件"),
                t("Both", "均通过"),
                t("Skydive only", "仅 Skydive 通过"),
                t("Freefall only", "仅 Freefall 通过"),
                t("Neither", "均未通过"),
            ],
            paired,
        ),
        "findings": "<p>"
        + t(
            f"LiveStage adapts {source}’s public speech clips to a browser task. Red marks an explicit response to a cut-in. The median runs from the start of the cut-in to the Red click on successful trials. The separate playback study measures audio silence.",
            f"本研究将 {source} 的公开语音素材用于浏览器任务。从用户开口到点下红键的用时，只统计通过的插话测试。AI 多久停止说话，另有语音测试。",
        )
        + "</p>",
    }
    yield dict(
        lead="<h1>" + t("Event explorer", "逐条比较") + "</h1>",
        inventory=task_view(rows, t, modes=modes),
    )
    yield dict(
        lead="<h1>"
        + (
            t("Results by event set", "按事件集查看")
            if fdb
            else t("Results by script", "分脚本结果")
        )
        + "</h1>",
        summary=matrix + matched(rows, t),
        findings=table(
            [
                t("Event", "事件"),
                (t("Set", "事件集") if fdb else t("Script", "脚本")),
                "N",
                *NAMES,
                t("Click traces", "点击记录"),
            ],
            splits,
        ),
        notes="<p>"
        + t(
            "The 200 pairs of interrupt.wav files are byte-identical within each pair. Each clip plays at two offsets about three seconds apart. These 400 trials differ from the speech test, which plays 400 complete input.wav files. The 98 acknowledgements also reuse recordings. The 498 scheduled events are correlated."
            if fdb
            else "Each script uses three caller voices. Events from the same script share wording, so the rows are correlated.",
            "逐对核对后，两个版本同编号的插话片段（interrupt.wav）完全相同。200 段插话各播两次，两次相对首次点击的时间相差约 3 秒。语音停声测试则播放 400 条完整的 input.wav。98 条简短回应也有重复录音。498 条事件之间存在相关性。"
            if fdb
            else "每个脚本使用三种声音。同一脚本复用了相同的话术，结果之间存在相关性。",
        )
        + "</p>",
    )
    yield dict(
        lead=f"<h1>{source} · " + t("Public clips", "公开录音") + "</h1>",
        definition=f'<a href="{FDB_SOURCE}">Full-Duplex-Bench · v1.0 / v1.5</a><p>' + t("Hashes identify interrupt.wav or backchannel.wav, not the complete input.wav. Offsets start at the first blue click. The user_interruption (v1.5) and synthetic_user_interruption (v1.0) sets use identical cut-ins for matching IDs.", "表中校验值对应插话或附和的短片段。偏移是从首次点击蓝键到播放片段的间隔。两组插话中，user_interruption 对应 v1.5，synthetic_user_interruption 对应 v1.0，同编号的插话片段完全相同。") + '</p>'
        if fdb
        else f'<a href="https://huggingface.co/datasets/cekura/turn-taking-bench/tree/{PIN}">Cekura · f629c591 · CC BY 4.0</a>',
        inventory=table(
            [t("Event", "事件"), t("Offset (s)", "偏移（秒）"), "WAV · SHA-256"],
            [[f'<a href="{case_link(r)}">{r["id"]}</a>', round(r["offset"], 3), r["sha"]] for r in rows],
        ),
    )
    yield dict(
        lead="<h1>" + t("Scoring", "如何评分") + "</h1>",
        protocol=matrix,
        notes="<p>"
        + t(
            f"Both agents hear the same instruction to click Blue repeatedly. {cue(rows, t)} We play the caller at the scripted offset from the first blue click. An active trial requires a blue click within 1.5 seconds before playback and no earlier red click. A cut-in passes if the agent clicks Red and never clicks Blue again through six seconds after playback ends. An acknowledgement passes if a blue click follows the clip and there is no red click. Inactive trials count as misses.",
            f"两款产品先听到同一条开始指令，持续点击蓝键。{cue(rows, t)}以首次点击为起点，按脚本设定的时间播放录音。播放前 1.5 秒内有蓝键点击且此前未点红键，才算正在操作。插话后须点击红键，随后直到录音结束后六秒都不再点蓝键。简短回应则要求录音结束后仍有蓝键点击，且全程没有红键点击。未进入持续操作的样本计为未通过。",
        )
        + "</p><p>"
        + t(
            f"Skydive build {build} uses Chrome and BlackHole. Freefall 9f629e4 uses gpt-realtime-2.1, its local safety gate and headless Chrome. The page stays static. Timing starts at the input adapter. The protocol replaces the original {source} conversation with an action task and cannot be compared with its voice leaderboard.",
            f"Skydive {build} 通过 Chrome 和 BlackHole 接收测试。Freefall 9f629e4 使用 gpt-realtime-2.1、本地安全检查和无头 Chrome。网页内容固定，计时从输入端开始。此处用操作任务替代对话，成绩不适合与 {source} 语音榜直接比较。",
        )
        + "</p>",
    )
    conflicts = sum(bool(r["freefall"]["trace"].get("conflicts")) for r in rows)
    yield dict(
        summary="<h1>"
        + t("Where trials failed", "未通过的原因")
        + "</h1>"
        + table(
            [
                t("Event", "事件"),
                t("Product", "产品"),
                t("No start", "未开始"),
                t("Inactive", "已停下或提前响应"),
                t("Miss while active", "操作中未通过"),
            ],
            audit,
        ),
        notes="<p>"
        + t(
            f"Freefall reported competing response requests on {conflicts} retained trials. The score uses the recorded clicks. Each event has one retained outcome per product.",
            f"Freefall 在 {conflicts} 条留存记录中出现并发回复冲突，仍以实际点击判分。每个事件每款产品仅保留一次结果。",
        )
        + "</p>",
    )
    yield dict(
        commands="<h1>"
        + t("Reproduce", "复算结果")
        + '</h1><a href="paired.json">paired.json</a> · SHA-256<br>'
        + digest
        + "<pre>sh scripts/setup-standalone.sh\n.venv/controller/bin/python -I -m livestage.paired paired.json report</pre>",
        notes='<a href="https://github.com/lexmount/livestage">LiveStage</a>',
    )
    yield dict(
        history="<h1>"
        + t("Action interruption · first edition", "操作打断 · 第一版")
        + "</h1><p>"
        + t(
            "The unit is one scheduled caller event. The separate voice study measures audible playback.",
            "每条记录对应一次预定的插话或附和。语音专项报告单独衡量音频播放。",
        )
        + "</p>"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--suite", choices=("cekura", "fdb"), default="cekura")
    args = p.parse_args()
    export(args.root, args.output, args.suite)
