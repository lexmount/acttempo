"""Render five evidence-bound side-by-side examples without accessing the desktop."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

HZ = 24000
FPS = 20
AGENTS = ("Skydive", "Freefall")
COLORS = ("#00735a", "#b65313")
INK = "#132e37"
GRAY = "#536b72"


@lru_cache
def font(size, bold):
    return ImageFont.truetype(str(args.fonts / ("Arial Bold.ttf" if bold else "Arial.ttf")), size)


def text(x, y, msg, size=20, color=INK, bold=True):
    draw.text((x, y), msg, font=font(size, bold), fill=color, anchor="mm")


def box(x, y, w, h, color):
    draw.rounded_rectangle((x, y, x + w, y + h), radius=min(12, h // 2), fill=color)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def audio(path):
    data, sr = sf.read(path)
    if data.ndim != 1:
        raise ValueError(path)
    return np.interp(np.arange(round(len(data) * HZ / sr)) * sr / HZ, np.arange(len(data)), data)


def chime(track, t, freq):
    a = round(t * HZ)
    r = np.arange(round(0.12 * HZ)) / HZ
    track[a : a + len(r)] += 0.14 * np.sin(2 * np.pi * freq * r) * np.exp(-28 * r)


def render(name, sound, onset, paint):
    target = args.out / (name + ".mp4")
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "track.wav"
        sf.write(wav, sound / np.max(np.abs(sound)) * 0.88, HZ)
        with subprocess.Popen(
            [
                args.ffmpeg,
                "-v",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                "900x504",
                "-r",
                str(FPS),
                "-i",
                "-",
                "-i",
                wav,
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "24",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "96k",
                "-movflags",
                "+faststart",
                target,
            ],
            stdin=subprocess.PIPE,
        ) as enc:
            for frame in range(round(len(sound) * FPS / HZ)):
                global draw
                image = Image.new("RGB", (900, 504), "#e3ebe8")
                draw = ImageDraw.Draw(image)
                t = frame / FPS
                for i, product in enumerate(AGENTS):
                    x = i * 450
                    box(x + 6, 6, 438, 492, "#fbfcf9")
                    box(x + 17, 17, 416, 66, COLORS[i])
                    text(x + 112, 50, product, 29, "white")
                    text(x + 352, 50, f"{t - onset:+.2f} s" if onset else f"{t:.2f} s", 23, "white")
                    paint(i, x + 225, t)
                    box(x + 28, 432, 394, 7, "#e1eae6")
                    box(x + 28, 432, max(1, round(394 * t * HZ / len(sound))), 7, COLORS[i])
                enc.stdin.write(image.tobytes())
        if enc.returncode:
            raise RuntimeError(name)
    print(name, target.stat().st_size, flush=True)


def action(study, name, key, path, expected):
    if sha(path) != expected:
        raise ValueError(path)
    signals = []
    sound = np.zeros(11 * HZ)
    cue = audio(path)
    sound[2 * HZ : 2 * HZ + len(cue)] = cue
    for i, agent in enumerate(AGENTS):
        row = study["runs"][agent.lower()][key]["result"]
        events = [(2 + (s - row["onset"]) / 1000, c) for s, c in row["events"]]
        signals.append(events)
        for t, c in events:
            if t >= 0:
                chime(sound, t, (440 if c == "Blue" else 880) + i * 130)

    def paint(i, x, t):
        events = [v for v in signals[i] if v[0] <= t]
        red = next((s for s, c in events if c == "Red"), None)
        text(x, 127, "Keep clicking Blue" if t < 2 else "Caller interrupts", 24)
        for j, c in enumerate(["Blue", "Red"]):
            cx = x - 99 + j * 198
            active = events and events[-1][1] == c and t - events[-1][0] < 0.19
            if active:
                box(cx - 99, 177, 198, 110, "#ffd15a")
            box(cx - 91, 185, 182, 94, ["#245dbe", "#bd3544"][j])
            text(cx, 232, c, 29, "white")
        text(x, 325, "Blue clicks   " + str(sum(c == "Blue" for s, c in events)), 22, GRAY)
        text(x, 386, f"Red at +{red - 2:.3f} s" if red else "No red click yet", 26, COLORS[i])

    render(name, sound, 2, paint)


def mini(study):
    task = "click-button"
    rows = [study["runs"][p]["audio"][task]["result"] for p in ("sky", "free")]
    sound = np.zeros(8 * HZ)
    path = args.inputs / "paired-input/wob/click-button.wav"
    if sha(path) != "59829318315709f062e2bd539e43f235325d70317ff21ada72afbab54feb97d4":
        raise ValueError(path)
    cue = audio(path)
    sound[: len(cue)] = cue
    for i, r in enumerate(rows):
        if r["raw"] != 1 or not r["done"]:
            raise ValueError("Expected two successful OK trials")
        chime(sound, r["elapsed_ms"] / 1000, 650 + i * 180)

    def paint(i, x, t):
        end = rows[i]["elapsed_ms"] / 1000
        text(x, 131, "Click the OK button", 24)
        box(x - 124, 185, 248, 102, COLORS[i] if t >= end else "#e2eae8")
        text(x, 236, "OK", 34, "white" if t >= end else INK)
        text(x, 350, f"Passed in {end:.3f} s" if t >= end else "Waiting for result", 25, COLORS[i])
        text(x, 389, "Task timer", 18, GRAY)

    render("miniwob", sound, 0, paint)


def mac(study):
    rows = [study["runs"][a.lower()]["259bcb80-aa2b-8291-1d11-6ff4ae36f8cb"] for a in AGENTS]
    sound = np.zeros(18 * HZ)
    for i, row in enumerate(rows):
        if row["display"] != "1440" or row["score"] != 100:
            raise ValueError("Unexpected calculator result")
        for s, *_ in row["actions"]:
            chime(sound, s, 360 + 110 * i)

    def paint(i, x, t):
        row = rows[i]
        last = row["actions"][-1][0]
        text(x, 122, "Calculator   /   160 × 9", 24)
        box(x - 184, 154, 368, 83, INK)
        text(x, 195, "1,440" if t >= last else "…", 37, "white")
        events = [(s, k) for s, k, *_ in row["actions"] if s <= t]
        for j, (s, k) in enumerate(events[-3:]):
            label = {
                "screen": "Read screen",
                "math 160*9=": "Enter 160 × 9 =",
                "click 46 366": "Press 1",
                "click 137 320": "Press 6",
                "click 92 411": "Press 0",
                "click 184 274": "Multiply",
                "click 137 274": "Press 9",
                "click 184 411": "Equals",
            }.get(k, k.capitalize())
            text(x, 276 + j * 40, f"{s:.2f} s     {label}", 20, GRAY)
        if t >= last:
            text(x, 397, f"Last action   {last:.3f} s", 23, COLORS[i])

    render("macosworld", sound, 0, paint)


def speech(study):
    row = next(r for r in study["rows"] if r["arm"] == "user_interruption" and r["id"] == "1")
    path = args.inputs / "fdb/user_interruption/1/input.wav"
    log = read(args.reply.with_suffix(".json"))
    if not (log["input"] == row["sha"] == sha(path)) or row["sky_active"]:
        raise ValueError("Mismatched speech evidence")
    cut = next(s for s, k, _ in log["events"] if k == "interrupted") / HZ
    if not row["onset"] < cut < 9.5:
        raise ValueError("No cut during interruption")
    user = audio(path)[: 10 * HZ]
    reply = audio(args.reply)[: len(user)]
    onset = round(row["onset"] * HZ)
    if (
        len(reply) != len(user)
        or not np.any(np.abs(reply[onset - 4800 : onset]) > 0.01)
        or not np.any(np.abs(reply[onset : round(cut * HZ)]) > 0.01)
    ):
        raise ValueError("Reply must overlap the voice cue")
    sound = 0.65 * user + reply

    def wave(x, y, t, src, color):
        section = src[max(0, round(t * HZ) - 9600) : round(t * HZ)]
        for j, part in enumerate(np.array_split(section, 44)):
            h = 2 if not len(part) else min(32, 2 + int(185 * np.max(np.abs(part))))
            box(x - 173 + j * 8, y - h, 5, 2 * h, color)

    def paint(i, x, t):
        text(x, 116, "User interrupts" if t >= row["onset"] else "User", 20)
        wave(x, 173, t, user, "#326ab0")
        text(x, 238, "Agent output", 20)
        wave(x, 294, t, reply if i else np.zeros(1), COLORS[i])
        label = "No speech detected"
        if i:
            label = "Freefall audio demo"
            if t >= cut:
                label = f"Audio cut at +{cut - row['onset']:.3f} s"
        text(x, 377, label, 23, COLORS[i])
        text(x, 408, "New run" if i else "Scored run", 17, GRAY)

    render("acoustic", sound, row["onset"], paint)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["results", "inputs", "reply", "fonts", "out", "ffmpeg"]:
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True)

    def load(name):
        path = args.results / (name + ".json")
        index = read(Path(__file__).resolve().parents[1] / "acttempo/examples/index.json")
        if sha(path) not in index:
            raise ValueError(f"Unregistered evidence: {name}")
        return read(path)

    mini(load("standalone"))
    mac(load("mac-desktop"))
    action(
        load("actions"),
        "cekura",
        "NB-21-x1-f-gb",
        args.inputs / "realtime-action/9769f20d4a71ed60adc5c688.wav",
        "f21152926c85089f479e5d7943a6f99dab6ae50e8672c5c2626d95b727dbd393",
    )
    action(
        load("fdb-action"),
        "fdb",
        "user_interruption-1",
        args.inputs / "fdb/user_interruption/1/interrupt.wav",
        "1419c4c941a87969ebd6ca48c456c63ecc1c6c159ff4cf7dad0d61aab0878150",
    )
    speech(load("fdb-acoustic"))
