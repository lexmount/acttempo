"""Join two actual browser captures at their task start, without retiming either."""

import argparse
import hashlib
import json
import math
import subprocess
import tempfile
from pathlib import Path

PRODUCTS = ("skydive", "freefall")


def source(folder, product):
    row = json.loads((folder / "trial.json").read_bytes())
    if row["product"] != product or not math.isfinite(row["trim"]) or row["trim"] < 0:
        raise ValueError("Mismatched recording")
    for name in ["screen.webm", "audio.wav"]:
        path = folder / name
        if (
            not path.stat().st_size
            or hashlib.sha256(path.read_bytes()).hexdigest() != row["files"][name]
        ):
            raise ValueError(f"Damaged {name}")
    return row


def pair(left, right):
    rows = [
        source(folder, product) for folder, product in zip([left, right], PRODUCTS, strict=True)
    ]
    if any(rows[0][k] != rows[1][k] for k in ("task", "case")):
        raise ValueError("Different tasks")
    return rows


def audio_filters():
    return [f"[{2 * i + 1}:a]pan=mono|c0=0.65*c0+0.8*c1,apad[a{i}]" for i in range(2)] + [
        "[a0][a1]join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR[audio]"
    ]


def render(args):
    from PIL import Image, ImageDraw, ImageFont

    folders = [args.left, args.right]
    rows = pair(*folders)
    case = rows[0]["case"]
    header = Image.new("RGB", (1600, 144), "#102d29")
    draw = ImageDraw.Draw(header)
    font = ImageFont.truetype(str(args.font), 40)
    caption = ImageFont.truetype(str(args.font), 25)
    inputs = []
    filters = []
    for i, (row, folder) in enumerate(zip(rows, folders, strict=True)):
        result = row["result"]
        label = "Left" if not i else "Right"
        if case in ("fdb", "cekura"):
            label += f" channel   /   Cut-in at {(result['onset'] - result['start']) / 1000:.2f} s"
        elif case == "macosworld":
            label += "   /   Remote Mac   /   Calculator"
        else:
            label += " channel   /   " + ("Live audio" if case == "acoustic" else "MiniWoB++")
        draw.text(
            (i * 800 + 38, 23),
            row["product"].capitalize(),
            font=font,
            fill=["#8cecc8", "#ffc176"][i],
        )
        draw.text((i * 800 + 38, 85), label, font=caption, fill="white")
        inputs += ["-i", folder / "screen.webm", "-i", folder / "audio.wav"]
        trim = row["trim"] - args.video_lead_ms[i] / 1000
        if trim < 0 or abs(args.video_lead_ms[i]) > 1000:
            raise ValueError("Check video clock calibration")
        crop = "crop=660:450:0:0," if case == "miniwob" else ""
        filters.append(
            f"[{2 * i}:v]trim=start={trim},setpts=PTS-STARTPTS,fps=20,{crop}scale=796:700:force_original_aspect_ratio=decrease,pad=800:752:(ow-iw)/2:(oh-ih)/2:color=0x102d29,setsar=1[v{i}]"
        )

    filters.extend(
        [
            "[v0][v1]hstack[body]",
            "[body]pad=1600:896:0:144[base]",
            "[base][4:v]overlay=0:0:format=auto,format=yuv420p[video]",
            *audio_filters(),
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "header.png"
        header.save(png)
        subprocess.run(
            [
                args.ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                *inputs,
                "-i",
                png,
                "-filter_complex",
                ";".join(filters),
                "-map",
                "[video]",
                "-map",
                "[audio]",
                "-shortest",
                "-c:v",
                "libx264",
                "-crf",
                "21",
                "-preset",
                "fast",
                "-c:a",
                "aac",
                "-b:a",
                "112k",
                "-movflags",
                "+faststart",
                args.output,
            ],
            check=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("left", "right", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument(
        "--video-lead-ms",
        type=int,
        nargs=2,
        default=[0, 0],
        metavar=("LEFT", "RIGHT"),
        help="Measured video lead at the first visible synchronization cue, in milliseconds",
    )
    parser.add_argument(
        "--font", type=Path, default=Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
    )
    render(parser.parse_args())
