"""Render an offline Freefall interruption report from both complete cohorts."""

import argparse
import csv
import html
import json
import math
import statistics
from collections import Counter
from pathlib import Path

from harness.record_io import file_sha256

from .playback import inventory, measure, score


def render(root, output):
    manifest = inventory()
    rows = []
    blocks = []
    for label, suite in [
        ("v1.0", "synthetic_user_interruption"),
        ("v1.5", "user_interruption"),
    ]:
        group = []
        for i in range(1, 201):
            p = root / suite / f"{i}.json"
            key = f"{suite}/{i}"
            x = json.loads(p.read_bytes())
            start = manifest[key][1]
            primary = score(key, x, manifest)
            signal = next((t for t, k in x["responses"] if k == "interrupted" and t >= start), None)
            status = primary["status"]
            if status == "matched":
                status = "Matched stop"
            else:
                status = status.capitalize()
            row = dict(
                clip=key,
                status=status,
                onset_s=start,
                signal_ms=None if signal is None else round(1000 * (signal - start)),
                stop_ms=primary.get("stop_ms"),
                stop_60dB=measure(x, start, 0.001).get("stop_ms"),
                stop_40dB=measure(x, start, 0.01).get("stop_ms"),
                max_input_lag_ms=round(x["maxLag"] * 1000),
                input_sha256=x["sha"],
                trace_sha256=file_sha256(p),
            )
            group.append(row)
            rows.append(row)
        counts = Counter(r["status"] for r in group)
        print(label, len(group), counts)
        summary = []
        for k, l in [("stop_ms", "−50 dBFS"), ("stop_60dB", "−60 dBFS"), ("stop_40dB", "−40 dBFS")]:
            d = sorted(r[k] for r in group if r[k] is not None)
            if d:
                values = [l, len(d), statistics.median(d), d[math.ceil(0.95 * len(d)) - 1]]
                print(values)
                summary.append("<tr>" + "".join(f"<td>{v}</td>" for v in values) + "</tr>")
        blocks.append(
            f"<section><h2>{label} interruptions · {len(group)} trials</h2><p>"
            + " · ".join(f"{n} {k.lower()}" for k, n in counts.items())
            + "</p><table><tr><th>Peak threshold</th><th>Matched stops</th><th>Median (ms)</th><th>P95 (ms)</th></tr>"
            + "".join(summary)
            + "</table></section>"
        )
    assert len(rows) == len(set(r["clip"] for r in rows))
    output.mkdir(parents=True, exist_ok=True)
    with (output / "playback.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    page = (
        """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><title>Freefall Live · Interruption timing</title><style>body{font:16px/1.55 system-ui;color:#192d28;max-width:940px;margin:5vh auto;padding:0 20px}small,a{color:#116545}h1{font-size:clamp(28px,5vw,44px);letter-spacing:-.035em}section{border-top:1px solid #ddd;margin:28px 0}table{width:100%;text-align:left;font-size:14px;font-variant-numeric:tabular-nums;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #ddd}input{font:inherit;padding:9px;width:90%}tr:hover{background:#f0f6f4}div{overflow:auto}</style><small>LiveStage　 /　 FULL-DUPLEX-BENCH　 /　 ENGLISH</small><h1>When does Freefall Live stop speaking?</h1><p>Latency runs from the annotated start of a user interruption to the end of the last audible block before silence. The figures cover only stops that can be linked to an interrupt event. Each version contains 200 complete recordings. Matching IDs share the same opening and cut-in clips, with the cut-in about three seconds later in v1.0. Unmatched trials remain in the table.</p>"""
        + "".join(blocks)
        + """
<h2>Measurement</h2><p>Input audio streamed directly to the realtime backend. Freefall’s Swift VoicePlayer played the reply into BlackHole. The player received the interrupt event directly from the test adapter. This isolates playback from room acoustics and excludes the full app’s message transport. The input clock uses the recording annotation and includes scheduling uncertainty.</p>
<p>Each 10 ms block records a peak level. We require activity in the 250 ms before and 150 ms after user onset. A matched stop begins at least 250 ms of silence within 100 ms of the first interrupt signal following onset. These are exploratory choices. The primary threshold is −50 dBFS. The other two rows show sensitivity to the cutoff. Each trial contributes at most once per threshold. No Skydive voice measurement is included.</p>
<h2>Individual recordings</h2><p>All times below are milliseconds from user onset except input lag. A dash denotes a missing event or an unverified stop.</p><input aria-label="Filter rows" placeholder="Filter by clip or outcome" oninput="for(let r of document.querySelectorAll('tbody#records tr'))r.hidden=!r.innerText.toLowerCase().includes(this.value.toLowerCase())"><div><table><thead><tr><th>Clip</th><th>Outcome</th><th>Signal</th><th>Stop</th><th>Max input lag</th></tr></thead><tbody id=records>"""
    )
    for row in rows:
        page += (
            "<tr>"
            + "".join(
                "<td>" + html.escape(str(row[k] if row[k] is not None else "—")) + "</td>"
                for k in ["clip", "status", "signal_ms", "stop_ms", "max_input_lag_ms"]
            )
            + "</tr>"
        )
    (output / "Freefall-playback.html").write_text(page + "</tbody></table></div></html>")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.root, args.output)
