"""Build an offline index over five bilingual paired reports."""

import argparse
import json
from pathlib import Path
from statistics import median

from harness.reporting import shell

from ostone import acoustic_pair, action_report, cohort, desktop_overview


def build(root):
    def read(study):
        files = [root / study / lang for lang in ("en", "zh")]
        for folder in files:
            for name in ("index", "tasks", "review", "methods"):
                if not (folder / (name + ".html")).is_file():
                    raise ValueError(f"Missing {study} {name}")
        en, zh = [(folder / "paired.json").read_bytes() for folder in files]
        if en != zh:
            raise ValueError(f"Evidence differs across languages for {study}")
        return json.loads(en)

    mini = cohort.pair(read("miniwob"))
    desktop = desktop_overview.rows(read("macOSWorld"))
    shared = [r for r in desktop if r["done"]]
    if not shared:
        raise ValueError("No paired desktop results")
    actions = {}
    for name in ("cekura", "fdb"):
        data = read(name)
        action_report.pair(data, name)
        actions[name] = list(data["outcomes"].values())
    sound = acoustic_pair.rows(read("speech"))
    for lang, other in (("en", "zh"), ("zh", "en")):

        def t(en, zh, locale=lang):
            return en if locale == "en" else zh

        def row(study, label, n, a, b, locale=lang):
            def rate(x):
                return f"<strong>{x / n:.1%}</strong> <span>{x}/{n}</span>"

            return f'<tr><td><a href="{study}/{locale}/index.html">{label}</a></td><td>{rate(a)}</td><td>{rate(b)}</td><td><a href="{study}/{locale}/tasks.html">{t("Cases", "逐题")}</a> · <a href="{study}/{locale}/review.html">{t("Audit", "核查")}</a></td></tr>'

        body = []
        for arm, title in [("typed", t("Typed", "文字")), ("audio", t("Spoken", "语音"))]:
            group = [r for r in mini if r["arm"] == arm]
            body.append(
                row(
                    "miniwob",
                    "MiniWoB++ · " + title,
                    len(group),
                    sum(r["sky"] == 1 for r in group),
                    sum(r["done"] and r["free"] == 1 for r in group),
                )
            )
        sky, free = [sum(r[k] for r in shared) for k in ("sky", "free")]
        both = sum(r["sky"] and r["free"] for r in shared)
        body.append(row("macOSWorld", "macOSWorld", len(shared), sky, free))
        for study, name in [("cekura", "Cekura"), ("fdb", "Full-Duplex-Bench")]:
            for kind, title in [
                ("barge_in", t("Stop", "停止操作")),
                ("backchannel", t("Continue", "继续操作")),
            ]:
                group = [r for r in actions[study] if r["kind"] == kind]
                body.append(
                    row(
                        study,
                        name + " · " + title,
                        len(group),
                        sum(r["skydive"] for r in group),
                        sum(r["freefall"] for r in group),
                    )
                )
        sound_count = sum(r["sky_active"] for r in sound)
        times = []
        for suite, label in zip(
            acoustic_pair.SUITES, [t("Human", "真人"), t("Synthetic", "合成")], strict=True
        ):
            group = [r for r in sound if r["arm"] == suite]
            ms = [r["stop_ms"] for r in group if r["stop_ms"] is not None]
            value = f"{median(ms):g} ms" if ms else "—"
            times.append(
                f"<tr><td>{label}</td><td>{len(ms)}/{len(group)}</td><td>{value}</td></tr>"
            )
        header = shell.header(
            language=lang,
            brand="OStone",
            home=lang + ".html",
            links=[(lang + ".html", t("Comparison", "对比"))],
            current=lang + ".html",
            switch=(other + ".html", other),
        )
        summary = t(
            f"Both agents ran on {len(shared)} of the {len(desktop)} English macOSWorld tasks. Skydive earned full credit on {sky} and Freefall on {free}. They shared {both} successes.",
            f"macOSWorld 共 {len(desktop)} 道英文题，双方实测了相同的 {len(shared)} 题。Skydive 在 {sky} 题拿到满分，Freefall 在 {free} 题拿到满分，其中 {both} 题双方都通过。",
        )
        note = t(
            "Browser and desktop scores count full credit. The two interruption studies check whether clicks stopped after a cut-in or continued through a brief acknowledgement. Each row has its own denominator.",
            "浏览器和桌面任务按满分率计算。两组操作打断测试分别检查用户插话后是否停止点击、简短附和时是否继续点击。每行单独统计。",
        )
        audio = t(
            f"Skydive produced detectable app audio in {sound_count}/{len(sound)} recordings. There is no verified Skydive stop latency. The table shows Freefall stops that matched an interruption signal. Only those stops contribute to the median.",
            f"共 {len(sound)} 条录音，Skydive 有 {sound_count} 条检测到应用声音，无法估算停声延迟。下表只对 Freefall 停声与打断信号吻合的样本计算中位数。",
        )
        page = f'''<!doctype html><html lang="{lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Skydive × Freefall · OStone</title><link rel="stylesheet" href="macOSWorld/report.css">{shell.HEAD_SCRIPT}
<style>
main table{{min-width:0!important}}main table :is(th,td){{white-space:normal!important}}td span{{display:block;font-size:.85em;color:var(--muted)}}
@media(max-width:620px){{main table{{table-layout:fixed}}main th,main td{{font-size:12px!important;padding:8px 4px!important}}main th:first-child{{width:32%}}}}
</style>
<body>{header}<main><h1>Skydive × Freefall</h1><p>{summary}</p>
<h2>{t("Computer tasks and voice commands", "电脑任务与语音指令")}</h2><p>{note}</p>
<div><table><thead><tr><th>{t("Study", "测试")}</th><th>Skydive</th><th>Freefall</th><th>{t("Evidence", "证据")}</th></tr></thead><tbody>{"".join(body)}</tbody></table></div>
<h2><a href="speech/{lang}/index.html">{t("Playback interruption", "语音打断与停声延迟")}</a></h2><p>{audio}</p>
<table><thead><tr><th>Full-Duplex-Bench</th><th>{t("Matched stops", "有效停声")}</th><th>{t("Freefall median", "Freefall 中位数")}</th></tr></thead><tbody>{"".join(times)}</tbody></table>
<p><a href="speech/{lang}/tasks.html">{t("Inspect recordings", "逐条查看录音结果")}</a> · <a href="speech/{lang}/methods.html">{t("Audio methods", "声音测量方法")}</a></p></main></body></html>'''
        (root / (lang + ".html")).write_text(page, encoding="utf-8")
    (root / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=en.html"><a href="en.html">English</a> · <a href="zh.html">中文</a>'
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    build(parser.parse_args().root)
