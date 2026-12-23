"""Recompute matched acoustic observations from two independent capture paths."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

from harness.record_io import canonical_json_sha256, file_sha256
from harness.reporting import charts

from .paired import case_link, table
from .playback import CUTOFF, MODEL, inventory, score

EDITION = "fdb-acoustic-1"
SUITES = ("user_interruption", "synthetic_user_interruption")
REVISIONS = {
    "c01cc29ed92b41558d40972b5ee000ddf59739664672beace52d26d99971bf3a",
    "8727690644708f149268b8c6e9d352c7a5a8f52960109a6b02565537e86f1ef8",
    "313bbe05e78b36be752ff6473962030672981394c08949f4c00d6479d3b5267f",
    "333a6e4b9c689486a5b26fa0c09f5ac30cf2720fc4a82ca360a6dfb3a9ac8d93",
    "5227e2da2bfe53f6e508de1dd6b8fb7b04ff158be23bd6148be5577a002be3c6",
}


def app_levels(result, duration, onset):
    blocks = result["blocks"]
    if (
        not blocks
        or blocks[0][0] > -0.25
        or blocks[-1][0] < duration + 2.75
        or result["onset"] != onset
        or not abs(result["duration"] - duration) < 0.001
        or not abs(result["end"] - result["begin"] - duration) <= 0.5
    ):
        raise ValueError("Inconsistent playback span")
    active = []
    end = None
    for t, d, peak in blocks:
        if (
            not math.isfinite(t)
            or not 0 < d <= 0.025
            or not math.isfinite(peak)
            or peak < 0
            or (end is not None and abs(t - end) > 0.003)
        ):
            raise ValueError("Invalid app output stream")
        end = t + d
        if peak > CUTOFF:
            active.append(t)
    overlap = (
        onset is not None
        and any(onset - 0.25 <= t < onset for t in active)
        and any(onset <= t <= onset + 0.15 for t in active)
    )
    if result["output_active"] is not bool(active) or result["overlap"] is not overlap:
        raise ValueError("Output flags disagree with samples")
    return bool(active), overlap


def export(freefall, skydive):
    manifest = inventory()
    records = []
    for suite in SUITES:
        for i in range(1, 201):
            key = f"{suite}/{i}"
            sha, onset = manifest[key]
            f = freefall / (key + ".json")
            raw = json.loads(f.read_bytes())
            result = score(key, raw, manifest)
            name = key.replace("/", "-")
            s = skydive / (name + ".json")
            capture = json.loads(s.read_bytes())
            digest = capture.pop("digest")
            revision = capture["revision"]
            profile = dict(build="1002610", suite="Full-Duplex-Bench")
            if (
                revision not in REVISIONS
                or canonical_json_sha256(capture, allow_nan=False) != digest
                or capture["binding"] != canonical_json_sha256([revision, profile, name, sha])
            ):
                raise ValueError("Invalid Skydive recording binding")
            active, overlap = app_levels(capture["result"], raw["seconds"], onset)
            records.append(
                dict(
                    id=str(i),
                    arm=suite,
                    sha=sha,
                    onset=onset,
                    sky_active=active,
                    sky_overlap=overlap,
                    free_active=any(v > CUTOFF for _, v, _ in raw["frames"]),
                    status=result["status"],
                    stop_ms=result.get("stop_ms"),
                    signal_ms=result.get("signal_ms"),
                    sky_trace=file_sha256(s),
                    free_trace=file_sha256(f),
                )
            )
    return dict(edition=EDITION, rows=records)


def rows(data):
    import re

    items = data["rows"]
    expected = {f"{s}/{i}" for s in SUITES for i in range(1, 201)}
    manifest = inventory()
    for r in items:
        key = r["arm"] + "/" + r["id"]
        if key not in expected or manifest[key] != (r["sha"], r["onset"]):
            raise ValueError("Unexpected clip")
        expected.remove(key)
        if (
            not all(type(r[k]) is bool for k in ("sky_active", "sky_overlap", "free_active"))
            or r["sky_overlap"]
            and not r["sky_active"]
            or r["status"]
            not in ("matched", "no verified overlap", "unmatched signal", "no interrupt signal")
            or r["status"] != "no verified overlap"
            and not r["free_active"]
            or any(not re.fullmatch("[0-9a-f]{64}", r[k]) for k in ("sky_trace", "free_trace"))
        ):
            raise ValueError("Invalid acoustic observation")
        stop, signal = r["stop_ms"], r["signal_ms"]
        if r["status"] == "matched":
            if (
                not all(type(x) is int and x >= 0 for x in (stop, signal))
                or abs(stop - signal) > 100
            ):
                raise ValueError("Invalid stop time")
        elif stop is not None or signal is not None:
            raise ValueError("Unmatched latency")
    if expected:
        raise ValueError("Missing clips")
    return items


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("freefall", "skydive", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    data = export(args.freefall, args.skydive)
    rows(data)
    args.output.write_text(json.dumps(data, allow_nan=False, sort_keys=True))


def label(r):
    return "v1.5" if r["arm"] == SUITES[0] else "v1.0"


def status(r, t):
    return {
        "matched": t("Matched stop", "停声与信号吻合"),
        "no verified overlap": t("No verified overlap", "未确认声音重叠"),
        "unmatched signal": t("No matching stop", "停声与信号不匹配"),
        "no interrupt signal": t("No interruption signal", "无打断信号"),
    }[r["status"]]


def detail(r, t):
    yes = lambda value: t("Yes", "是") if value else t("No", "否")
    return dict(
        lead=f'<a href="tasks.html">{t("All clips", "全部录音")}</a><h1>{label(r)} · {r["id"]}</h1><p>{t("Cut-in", "用户插话")} {r["onset"]:.3f} s</p>',
        comparison=table(
            [t("Measurement", "观测项"), "Skydive", "Freefall"],
            [
                [t("Output detected", "检测到声音"), yes(r["sky_active"]), yes(r["free_active"])],
                [
                    t("Overlap", "插话前后都有声音"),
                    yes(r["sky_overlap"]),
                    yes(r["status"] != "no verified overlap"),
                ],
                [
                    t("Matched interruption signal (ms)", "匹配的打断信号（毫秒）"),
                    "—",
                    r["signal_ms"] if r["signal_ms"] is not None else "—",
                ],
                [
                    t("Matched stop (ms)", "停声耗时（毫秒）"),
                    "—",
                    r["stop_ms"] if r["stop_ms"] is not None else "—",
                ],
            ],
        ),
        notes=f"<p>Freefall · {status(r, t)}</p><p>{t('A dash indicates no measurable stop. Timing requires a spoken reply in progress.', '横线表示没有可计时的停声事件。没有正在播放的语音回答，就无法测量停声耗时。')}</p>"
        + "".join(
            f"<p>{name} · SHA-256</p><code>{r[key]}</code>"
            for name, key in [("WAV", "sha"), ("Skydive", "sky_trace"), ("Freefall", "free_trace")]
        ),
    )


def sections(items, t, digest):
    from collections import Counter

    total = len(items)
    groups = [[r for r in items if r["arm"] == s] for s in SUITES]
    sky, free = [sum(r[k] for r in items) for k in ("sky_active", "free_active")]
    matched = sum(r["status"] == "matched" for r in items)
    headline = t("How quickly did the agent stop speaking?", "用户插话后，智能体多久停止说话？")
    explanation = t(
        "The action test checks whether the agent changes what it clicks. Here we listen for a spoken reply already in progress when the user cuts in.",
        "听到用户改口后，能不能换个按钮点？这是动作测试。本项单独测语音，只有用户插话时智能体正在说话，才能计时。",
    )
    if not sky:
        explanation += t(
            f" Skydive gave no spoken reply in the mode tested. All {total} app tracks were silent. Stop latency and stop rate do not apply. This is not a score of zero.",
            f"Skydive 在测试模式下没有播放语音回答。{total} 次测试的应用音轨均为静音，无法计算停声时间和成功率，不能记作零分。",
        )
    stops = [r["stop_ms"] for r in items if r["status"] == "matched"]
    overlap = sum(r["status"] != "no verified overlap" for r in items)
    explanation += t(
        f" Freefall produced audio in {free} clips and was speaking at the cut-in in {overlap}. We verified {matched} stops across all {total} clips ({matched/total:.1%}).",
        f"Freefall 有 {free} 次发声，其中 {overlap} 次在用户插话时仍在说话。按全部 {total} 次测试计算，有 {matched} 次停声符合判定条件（{matched/total:.1%}）。",
    )
    if stops:
        explanation += t(
            f" The median time to silence was {median(stops):g} ms across those {matched} stops. This diagnostic is separate from the action ranking.",
            f"这 {matched} 次从用户开口到 Freefall 停声的中位用时为 {median(stops):g} 毫秒。该结果只描述这组录音中的停声情况，不计入两款产品的动作排名。",
        )
    caption = t("Clips with audible output above the threshold", "检测到超过阈值的输出声音")

    def stats(group):
        times = sorted(r["stop_ms"] for r in group if r["stop_ms"] is not None)
        return [
            label(group[0]),
            len(group),
            len(times),
            median(times) if times else "—",
            times[math.ceil(0.95 * len(times)) - 1] if times else "—",
        ]

    results = table(
        [
            t("Input version (Freefall)", "输入版本（Freefall）"),
            t("Clips", "录音数"),
            t("Matched", "有效停声"),
            t("Median (ms)", "中位数（毫秒）"),
            "P95 (ms)",
        ],
        [stats(g) for g in groups],
    )
    yield dict(
        lead=f"<h1>{headline}</h1><p>Full-Duplex-Bench · Skydive × Freefall</p><p>{explanation}</p>",
        **{
            "core-comparison": charts.charts(
                charts.ranked_bars(
                    [
                        charts.Bar.rate(n, v, total, "tasks.html")
                        for n, v in [("Skydive", sky), ("Freefall", free)]
                    ],
                    title=caption,
                    caption=t(f"{total} clips per product", f"每款产品各 {total} 条"),
                )
            )
        },
        summary="<p>"
        + t(
            "The bars measure output detection. They do not measure how well an agent handles interruptions.",
            "图中统计有声音输出的录音占比。评估打断效果还需要确认插话时正在播放，并测量停声时间。",
        )
        + "</p>",
        findings=results,
    )

    def link(r):
        return f'<a href="{case_link(r)}">{label(r)} {r["id"]}</a>'

    yield dict(
        lead=f"<h1>{t('Explore the recordings', '逐条查看录音')}</h1>",
        inventory=table(
            [
                t("Clip", "录音"),
                t("Skydive sound", "Skydive 有声"),
                "Freefall",
                t("Stop (ms)", "停声（毫秒）"),
            ],
            [
                [
                    link(r),
                    t("Yes", "是") if r["sky_active"] else t("No", "否"),
                    status(r, t),
                    r["stop_ms"] if r["stop_ms"] is not None else "—",
                ]
                for r in items
            ],
        ),
    )
    yield dict(
        lead="<h1>" + t("Which stops can be timed?", "哪些停声可以计时？") + "</h1>",
        summary=results,
        findings="<p>"
        + t(
            "A user can cut in before playback begins. Those clips tell us nothing about how long it takes to stop ongoing speech.",
            "用户可能在智能体发声前就插话了。这种情况下，无法测量停下正在播放的语音需要多久。",
        )
        + "</p>",
        notes="<p>"
        + t(
            "Each version contributes 200 complete inputs. The same 200 cut-in snippets occur at different times. Only verified stops enter each median, so the gap cannot be attributed to the type of voice.",
            "两组各有 200 条完整输入。同一段插话在两个版本里出现的时点不同，只有符合停声条件的样本才计入中位数。不能把差异归因于真人或合成语音。",
        )
        + "</p>",
    )
    yield dict(
        lead="<h1>Full-Duplex-Bench</h1>",
        definition="<p>"
        + t(
            "Each product heard 400 distinct input.wav files, 200 per version. Matching IDs share the same context and interruption clips. The cut-in occurs about three seconds later in v1.0 than in v1.5, measured from the start of the full input. Labels identify dataset versions, not speakers.",
            "两款产品都听了 400 条完整输入（input.wav），v1.5 和 v1.0 各 200 条。两个版本中，同编号的开场白和插话片段分别相同，但 v1.0 的插话约晚 3 秒。表中时间从完整录音开头算起。下表按数据集版本分组，版本名不代表说话人身份。",
        )
        + "</p>",
        inventory=table(
            [t("Clip", "录音"), t("Cut-in (s)", "插话时间（秒）")],
            [[link(r), f"{r['onset']:.3f}"] for r in items],
        ),
    )
    yield dict(
        lead="<h1>" + t("Measuring the end of playback", "如何判断停声") + "</h1>",
        protocol="<p>"
        + t(
            "ScreenCaptureKit isolated the Skydive app. Freefall audio was measured through BlackHole loopback. Both paths use a peak threshold of −50 dBFS and require output in the 250 ms before and 150 ms after the cut-in.",
            "ScreenCaptureKit 单独采集 Skydive 应用的声音。Freefall 通过 BlackHole 回环测量。两条路径都以 −50 dBFS 为峰值门槛，插话前 250 毫秒与插话后 150 毫秒内均需检测到声音。",
        )
        + "</p>",
        notes="<p>"
        + t(
            "A Freefall stop requires at least 250 ms of silence starting within 100 ms of the interruption signal. Latency runs from the annotated cut-in to the beginning of silence. A text reply has no acoustic duration.",
            "Freefall 停声需连续安静至少 250 毫秒，且安静的起点与打断信号相差不超过 100 毫秒。延迟从标注的插话时刻算到安静开始。文字回复不参与计时。",
        )
        + "</p>",
    )
    yield dict(
        summary="<h1>Freefall</h1>"
        + table(
            [t("Outcome", "观测结果"), t("Clips", "录音数")],
            Counter(status(r, t) for r in items).items(),
        ),
        notes=f"<p>Skydive · {t('Verified overlaps', '确认重叠')} {sum(r['sky_overlap'] for r in items)}/{total}</p>",
    )
    yield dict(
        commands=f"<h1>{t('Reproduce', '复算')}</h1><pre>python -m livestage.acoustic_pair captures skydive paired.json\npython -m livestage.paired paired.json report</pre>",
        notes=f'<p><a href="paired.json">JSON</a> · SHA-256 {digest}</p><p>{t("The first command requires raw measurements. The second rebuilds these pages from the linked file.", "第一条命令需要两组原始测量记录。第二条命令可使用本页提供的 JSON 重建报告。")}</p>',
    )
    yield dict(
        history=f"<h1>Full-Duplex-Bench · {t('Playback', '停声测量')}</h1><p>Skydive 1002610 · Freefall Live / {MODEL}</p>"
    )
