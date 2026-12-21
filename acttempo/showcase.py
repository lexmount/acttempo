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
        or len(raw) > 2_000_000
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
    options = ["并排" if zh else "Both", "Skydive", "Freefall"]
    views = "".join(
        f'<label><input type="radio" name="focus" value="{i}" {"checked" if i == 0 else ""}> {text}</label>'
        for i, text in enumerate(options)
    )
    return f"""<section class="sample">
    <small>{"同题对比" if zh else "HEAD TO HEAD"} · {escape(item["task"])}</small>
    <h2>{title}</h2><p>{task}</p>
    <details><summary>▶ {"播放对比" if zh else "Watch comparison"} · {(item["bytes"] + 999) // 1000} KB</summary>
    <p>{"独立补录，不计入榜单。左声道为 Skydive，右声道为 Freefall。" if zh else "Recorded separately from scored runs. Skydive is on the left channel and Freefall on the right."}</p>
    <fieldset><legend>{"画面" if zh else "View"}</legend>{views}</fieldset>
    <video controls playsinline preload="none" width="1600" height="896" aria-label="{title}" src="../{item["file"]}"></video>
    <a href="../{item["file"]}">{"打开视频" if zh else "Open video"}</a></details>
    <p>{check}</p>
    <small>ActTempo · ACT TEM-poh · {"Act 指行动，Tempo 指节奏。我们测量代理执行任务和响应变化的速度。" if zh else "Act means taking action. Tempo is the pace at which an agent acts and responds to change."}</small></section>"""


PLAYER_CSS = """
.sample{margin:1.5rem 0;padding:1.15rem;border:1px solid #7d998c66;border-radius:14px;overflow-wrap:anywhere}
.sample h2{margin:.5em 0}.sample summary{cursor:pointer;font-weight:600}
.sample fieldset{border:0;padding:0;display:flex;flex-wrap:wrap;gap:.8rem}
.sample label{cursor:pointer}.sample input{accent-color:#00735a}
.sample video{display:block;width:min(100%,800px);height:auto;aspect-ratio:900/504;margin:1rem auto;border-radius:10px;background:#13252b}
.sample fieldset:has(input[value="1"]:checked)+video,.sample fieldset:has(input[value="2"]:checked)+video{
 width:min(100%,410px);aspect-ratio:450/504;object-fit:cover;object-position:left}
.sample fieldset:has(input[value="2"]:checked)+video{object-position:right}
"""
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("digests", nargs="+")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(json.dumps({d: export(d, None if args.check else args.output) for d in args.digests}))
