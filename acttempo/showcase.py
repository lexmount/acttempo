"""Bind a small, optional teaching clip to one immutable study."""

import argparse
import hashlib
import json
from html import escape
from pathlib import Path

MEDIA = Path(__file__).with_name("examples")


def export(digest, output, media=MEDIA):
    item = json.loads((media / "index.json").read_bytes()).get(digest)
    if item is None:
        return None
    path = media / item["file"]
    if path.parent != media or path.suffix != ".mp4":
        raise ValueError("Invalid clip path")
    raw = path.read_bytes()
    if (
        len(raw) != item["bytes"]
        or len(raw) > 500_000
        or raw[4:8] != b"ftyp"
        or hashlib.sha256(raw).hexdigest() != item["sha256"]
    ):
        raise ValueError("Damaged example video")

    name = item["sha256"] + ".mp4"
    if output is not None:
        output.mkdir(parents=True, exist_ok=True)
        (output / name).write_bytes(raw)
    return {k: item[k] for k in ("task", "kind", "en", "zh", "bytes")} | {"file": name}


def panel(item, language):
    title, task, check = map(escape, item[language])
    zh = language == "zh"
    label = (
        ("Freefall 独立实录 · 不计分" if zh else "Freefall recording · unscored")
        if item["kind"] == "capture"
        else ("实测数据回放 · 非原始录屏" if zh else "Measured trace · reconstructed view")
    )
    return f"""<section class="sample">
    <small>{"任务示例" if zh else "EXAMPLE"} · {escape(item["task"])}</small>
    <h2>{title}</h2><p>{task}</p>
    <details><summary>▶ {"观看示例" if zh else "Watch example"} · {label} · {(item["bytes"] + 999) // 1000} KB</summary>
    <video controls playsinline preload="none" width="900" height="600" aria-label="{title}" src="../{item["file"]}"></video>
    <a href="../{item["file"]}">{"打开无声视频" if zh else "Open silent video"}</a></details>
    <p>{check}</p></section>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("digests", nargs="+")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(json.dumps({d: export(d, None if args.check else args.output) for d in args.digests}))
