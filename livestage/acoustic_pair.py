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


def label(r, t):
    return t("Human", "真人") if r["arm"] == SUITES[0] else t("Synthetic", "合成")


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
        lead=f'<a href="tasks.html">{t("All clips", "全部录音")}</a><h1>{label(r, t)} · {r["id"]}</h1><p>{t("Cut-in", "用户插话")} {r["onset"]:.3f} s</p>',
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
        notes=f"<p>Freefall · {status(r, t)}</p><p>{t('Skydive exposes no matching signal in this capture. A dash means no latency estimate.', '采集记录中没有可供匹配的 Skydive 打断信号。横线表示无法估算延迟。')}</p>"
        + "".join(
            f"<p>{name} · SHA-256</p><code>{r[key]}</code>"
            for name, key in [("WAV", "sha"), ("Skydive", "sky_trace"), ("Freefall", "free_trace")]
        ),
    )


def sections(items, t, digest):
    from collections import Counter

    groups = [[r for r in items if r["arm"] == s] for s in SUITES]
    sky, free = [sum(r[k] for r in items) for k in ("sky_active", "free_active")]
    matched = sum(r["status"] == "matched" for r in items)
    headline = t("How quickly did the agent stop speaking?", "用户插话后，代理多久停止说话？")
    explanation = t(
        "The action test checks whether the agent changes what it clicks. Here we listen for a spoken reply already in progress when the user cuts in.",
        "操作打断看代理听到插话后会不会改点红色。这里测的是语音停声，用户插话时，代理得正在说话，才能算出它多久停下来。",
    )
    if not sky:
        explanation += t(
            " We detected no Skydive speech in 400 clips, so there was no stop to time.",
            "Skydive 的 400 条录音均未检出语音，因此没有可测的停声时间。",
        )
    stops = [r["stop_ms"] for r in items if r["status"] == "matched"]
    overlap = sum(r["status"] != "no verified overlap" for r in items)
    explanation += t(
        f" Freefall produced audio in {free} clips and was speaking at the cut-in in {overlap}. We verified {matched} stops across all 400 clips ({matched/400:.1%}).",
        f"Freefall 有 {free} 条检出声音，其中 {overlap} 条在插话时仍在播放。全部 400 条中有 {matched} 条确认停声（{matched/400:.1%}）。",
    )
    if stops:
        explanation += t(
            f" The median time to silence was {median(stops):g} ms across those {matched} stops.",
            f"只统计这 {matched} 次有效停声，延迟中位数为 {median(stops):g} 毫秒。",
        )
    followup = ""
    if digest == "403d659cd223095f9f5a625fae4557c6f75553537d04e375b9eba31215038eed":
        followup = "<h2>" + t("Did Skydive hear the prompt?", "Skydive 听到了吗？") + "</h2>"
        followup += "<p>" + t(
            "We asked Skydive to say a random word and type it into a blank field. It typed “lighthouse” correctly without saying it. We also replayed two prompts, one about phones and one about fruit. Neither produced speech.",
            "我们请 Skydive 先读出一个随机词，再填进空白输入框。它正确填入了只在录音里出现的 lighthouse，却没有读出声。另两次复测分别询问手机趋势和吃水果的好处，两次都没有语音回答。",
        ) + "</p><p>" + t(
            "In all three checks, the app and system tracks were silent. Core Audio logged only the input feeder. A 300 ms test tone registered on both tracks and in Core Audio. These checks used build 1002633. The 400 scored clips used build 1002610.",
            "三次复测中，应用音轨和系统混音都没有声音，Core Audio 只记录到测试程序送入的语音。作为对照，300 毫秒的测试音在三处均可检测到。复测使用 1002633 版，原评测使用 1002610 版，复测不计入原来的 400 条。",
        ) + "</p>"
    caption = t("Clips with audible output above the threshold", "检测到超过阈值的输出声音")

    def stats(group):
        times = sorted(r["stop_ms"] for r in group if r["stop_ms"] is not None)
        return [
            label(group[0], t),
            len(group),
            len(times),
            median(times) if times else "—",
            times[math.ceil(0.95 * len(times)) - 1] if times else "—",
        ]

    results = table(
        [
            t("Freefall caller", "Freefall 输入来源"),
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
                        charts.Bar.rate(n, v, 400, "tasks.html")
                        for n, v in [("Skydive", sky), ("Freefall", free)]
                    ],
                    title=caption,
                    caption=t("400 clips per product", "每款产品各 400 条"),
                )
            )
        },
        summary="<p>"
        + t(
            "The bars measure output detection. They do not measure how well an agent handles interruptions.",
            "图中统计有声音输出的录音占比。评估打断效果还需要确认插话时正在播放，并测量停声时间。",
        )
        + "</p>",
        findings=results + followup,
    )

    def link(r):
        return f'<a href="{case_link(r)}">{label(r, t)} {r["id"]}</a>'

    yield dict(
        lead=f"<h1>{t('Explore the 400 recordings', '逐条查看 400 段录音')}</h1>",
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
            "用户可能在代理发声前就插话了。这种情况下，无法测量停下正在播放的语音需要多久。",
        )
        + "</p>",
        notes="<p>"
        + t(
            "The two medians describe different sets of matched stops. Their difference does not isolate the effect of a synthetic voice.",
            "两组中位数分别来自各自符合条件的录音，差异还受到入选样本的影响。",
        )
        + "</p>",
    )
    yield dict(
        lead="<h1>Full-Duplex-Bench</h1>",
        definition="<p>"
        + t(
            "The same English WAV files were played to both products. The cut-in time is measured from the start of the clip.",
            "两款产品接收相同的英文录音。插话时间从录音开始播放时算起。",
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
        notes=f"<p>Skydive · {t('Verified overlaps', '确认重叠')} {sum(r['sky_overlap'] for r in items)}/400</p>",
    )
    yield dict(
        commands=f"<h1>{t('Reproduce', '复算')}</h1><pre>python -m livestage.acoustic_pair captures skydive paired.json\npython -m livestage.paired paired.json report</pre>",
        notes=f'<p><a href="paired.json">JSON</a> · SHA-256 {digest}</p><p>{t("The first command requires raw measurements. The second rebuilds these pages from the linked file.", "第一条命令需要两组原始测量记录。第二条命令可使用本页提供的 JSON 重建报告。")}</p>',
    )
    yield dict(
        history=f"<h1>Full-Duplex-Bench · {t('Playback', '停声测量')}</h1><p>Skydive 1002610 · Freefall Live / {MODEL}</p>"
    )
