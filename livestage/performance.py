"""Recompute response times and observed usage from published trial records."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

PRODUCTS = ("skydive", "freefall")
CODES = {"skydive": "sky", "freefall": "free", "glide": "glide"}


def distribution(values):
    values = sorted(values)
    if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("Expected nonnegative finite milliseconds")
    n = len(values)
    return dict(
        n=n,
        medianMs=median(values) if n else None,
        p95Ms=values[math.ceil(n * 0.95) - 1] if n else None,
    )


def timings(data):
    edition = data.get("edition")
    runs = data.get("runs", {})
    result = {}
    products = PRODUCTS + (("glide",) if "glide" in runs else ())
    for product in products:
        rows = runs.get(product, {})
        record = dict(costUsd=None, usage={}, times={})
        times = record["times"]
        if edition == "standalone-1":
            for arm in ("typed", "audio"):
                trials = runs[CODES[product]][arm]
                times[arm] = distribution(v["result"]["elapsed_ms"] for v in trials.values())
        elif edition in ("action-1", "fdb-action-1"):
            times["switch"] = distribution(
                next(t - r["onset"] for t, c in r["events"] if c == "Red" and t >= r["onset"])
                for key, v in rows.items()
                if data["outcomes"][key]["kind"] == "barge_in" and data["outcomes"][key][product]
                for r in [v["result"]]
            )
            if product == "freefall":
                for field in ("audio_s", "frames", "tools"):
                    values = [v["result"].get(field) for v in rows.values()]
                    if values and all(
                        type(x) in (float, int) and math.isfinite(x) and x >= 0 for x in values
                    ):
                        record["usage"][field] = round(sum(values), 2)
                        if field == "audio_s":
                            record["inputAudioReferenceUsd"] = round(
                                sum(values) * 10 * 32 / 1_000_000, 4
                            )
        elif edition == "osworld-v2.1":
            times["session"]=distribution(r[product]["elapsed_ms"] for r in data["rows"])
            times["first"]=distribution(r[product]["first_ms"] for r in data["rows"] if r[product]["first_ms"] is not None)
        elif edition == "macosworld-1":
            times["first"] = distribution(
                round(first * 1000)
                for v in rows.values()
                if (first := next((t for t, cmd, _ in v["actions"] if cmd != "screen"), None))
                is not None
            )
        elif edition == "fdb-acoustic-1":
            clips = data["rows"]
            sky = product == "skydive"
            overlap = sum(
                r["sky_overlap"] if sky else r["status"] != "no verified overlap" for r in clips
            )
            stops = [] if sky else [r["stop_ms"] for r in clips if r["status"] == "matched"]
            record["clips"] = len(clips)
            record["overlap"] = overlap
            record["within1s"] = None if sky else sum(x <= 1000 for x in stops)
            times["silence"] = distribution(stops)
        else:
            raise ValueError("Unsupported study")
        result[product] = record
    return result


LABELS = {
    "session": ("Session duration", "会话耗时"),
    "typed": ("Typed session", "文字会话"),
    "audio": ("Spoken session", "语音会话"),
    "switch": ("Cue to correct switch", "提示开始至正确切换"),
    "first": ("First action recorded", "首次操作回传"),
    "silence": ("Speech onset to silence", "插话开始至停声"),
}
NOTES = {
    "session": ("Session time includes early stops and timeouts. First action measures time to the first returned desktop change or input frame. Trials with no input have no first action time.",
                "会话耗时包括提前停止和超时的任务。首次操作计时到执行输入后画面传回为止。没有操作的任务不计入首次操作耗时。"),
    "typed": (
        "All sessions, including failures. Skydive starts before submission or dictation. Freefall starts after the initial frame. These clocks cannot rank model speed.",
        "含未通过的会话。Skydive 从提交或语音输入前计时，Freefall 从首帧就绪后计时。起点不同，不能据此比较模型速度。",
    ),
    "first": (
        "From runner start to the first returned action frame, including setup and transport. Screenshot-only trials have no action time.",
        "从执行器启动到首次操作后画面返回，含初始化和传输。仅截图的任务不计入耗时。",
    ),
    "switch": (
        "Only successful cut-ins. The clock starts at the first sound of the cue and stops at the first red click. It includes listening time. Backchannels require continued clicking.",
        "只计成功切换的打断题。从提示音频开始到首次点击红色，包含听指令的时间。简短附和要求继续点击。",
    ),
    "silence": (
        "Freefall requires 250 ms of silence and a matching interruption event within 100 ms. Silence without a spoken reply has no stop time.",
        "Freefall 须连续静音 250 毫秒，停声与打断事件相差不超过 100 毫秒。没有正在播放的语音回答，就无法测量停声时间。",
    ),
}
GLIDE_CLOCK = (
    "Glide starts at the same point as Skydive, just before the instruction is sent or the microphone opens. It ran on a different Mac, so the times are not a controlled comparison.",
    "Glide 与 Skydive 的计时起点相同，都在发送指令或打开麦克风之前。Glide 在另一台 Mac 上运行，用时不构成严格对照。",
)
GLIDE_SWITCH = (
    "Glide ran on a different Mac, so the times are not a controlled comparison.",
    "Glide 在另一台 Mac 上运行，用时不构成严格对照。",
)
COST = (
    "No per-trial invoice or billable token breakdown was recorded. Cost is unknown for every product.",
    "各产品都没有逐题账单或完整计费明细，无法核算实际费用。",
)


def render(data, t):
    from .paired import table

    measurements = timings(data)
    rows = []
    for key, record in measurements.items():
        for label, d in record["times"].items():
            rows.append(
                [
                    key.capitalize(),
                    t(*LABELS[label]),
                    d["n"],
                    d["medianMs"] if d["n"] else "—",
                    d["p95Ms"] if d["n"] else "—",
                ]
            )
    kind = next(iter(measurements["skydive"]["times"]))
    body = table(
        [
            t("Product", "产品"),
            t("Interval", "计时区间"),
            "n",
            t("Median (ms)", "中位数（毫秒）"),
            "P95 (ms)",
        ],
        rows,
    )
    free = measurements["freefall"]
    if kind == "silence":
        total = free["clips"]
        matched = free["times"]["silence"]["n"]
        fast = free["within1s"]
        overlap = free["overlap"]
        body += f"<p>Freefall · {t('Matched stops', '有效停声')} {matched}/{total} ({matched / total:.1%}) · {t('Within 1 second', '一秒内停声')} {fast}/{total} ({fast / total:.1%}) · {t('Verified overlap', '确认重叠')} {overlap}/{total}</p>"
    if "glide" in measurements:
        body += "<p>" + t(*(GLIDE_SWITCH if kind == "switch" else GLIDE_CLOCK)) + "</p>"
    body += f"<p>{t(*NOTES[kind])}</p><p>{t(*COST)}</p>"
    usage = free["usage"]
    if set(usage) == {"audio_s", "frames", "tools"}:
        body += f"""<p>Freefall · {usage["audio_s"]} {t("s of input audio", "秒输入音频")} · {usage["frames"]} {t("frames", "帧")} · {usage["tools"]} {t("tool calls", "次工具调用")}</p>"""
    if "inputAudioReferenceUsd" in free:
        body += f"""<p>≈ ${free["inputAudioReferenceUsd"]:.2f} · {t("Freefall input audio alone, priced once at 10 tokens/s and $32 per million tokens. Excludes silence filtering, context reuse, images, text and output.", "仅估算 Freefall 输入音频。每秒按 10 个 token、每百万 token 32 美元计一次，未考虑静音过滤、上下文复用、图像、文字和输出。")} <a href="https://developers.openai.com/api/docs/models/gpt-realtime-2.1">GPT-Realtime-2.1</a> · <a href="https://developers.openai.com/api/docs/guides/voice-latency-cost?voice-api=realtime">{t("Audio tokens", "音频计量")}</a></p>"""
    return f"<h2>{t('Timing and cost', '速度与成本')}</h2>" + body


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    import hashlib

    results = {}
    for source in args.files:
        raw = source.read_bytes()
        results[hashlib.sha256(raw).hexdigest()] = timings(json.loads(raw))
    print(json.dumps(results, allow_nan=False))
