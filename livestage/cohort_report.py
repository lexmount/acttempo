"""Standalone browser edition of the shared paired report."""

import json
from collections import Counter
from html import escape as esc

from harness.reporting import charts

from .paired import ARMS, NAMES, breakdown, case_link, counts, family, table, task_view, timing


def glide_overview(groups, labels, t):
    """How Glide did beside the two paired products, with what a reader needs to judge it."""
    scores, links = [], ""
    for label, group in zip(labels, groups, strict=True):
        n = len(group)
        passed = [r for r in group if r["glide"] == 1]
        alone = [r for r in passed if r["sky"] != 1 and r["free"] != 1]
        missed = [r for r in group if r["glide"] != 1 and (r["sky"] == 1 or r["free"] == 1)]
        scores.append(
            [
                label,
                f"{len(passed)}/{n} ({len(passed) / n:.1%})",
                sum(r["sky"] == 1 for r in passed),
                sum(r["free"] == 1 for r in passed),
                len(alone),
                len(missed),
            ]
        )
        for title, rows in [
            (t("Only Glide earned full credit", "仅 Glide 满分"), alone),
            (t("Glide missed, another agent passed", "Glide 未满分，另有产品满分"), missed),
        ]:
            links += (
                f"<details><summary>{label} · {title} ({len(rows)})</summary>"
                + " · ".join(f'<a href="{case_link(r)}">{r["id"]}</a>' for r in rows)
                + "</details>"
            )
    return (
        "<h2>"
        + t("How Glide compares", "Glide 的表现")
        + "</h2><p>"
        + t(
            "Glide joined after the first two products and ran the same tasks, seed and recordings on a different Mac.",
            "Glide 在前两款产品之后加入，使用同一套题目、种子和录音，在另一台 Mac 上运行。",
        )
        + "</p>"
        + table(
            [
                t("Input", "输入"),
                "Glide",
                t("Skydive also passed", "Skydive 也满分"),
                t("Freefall also passed", "Freefall 也满分"),
                t("Only Glide", "仅 Glide"),
                t("Glide missed", "Glide 未满分而他方满分"),
            ],
            scores,
        )
        + links
        + "<p>"
        + t(
            "Lexmount develops Glide and also maintains LiveStage. Its developers practised on these 130 tasks at other seeds and studied its earlier misses at seed 1. Read the score as performance on familiar tasks.",
            "Glide 由 Lexmount 开发，LiveStage 也由 Lexmount 维护。开发期间用其他种子练习过这 130 道题，也分析过它在种子 1 上的失败题。这个成绩反映的是熟悉题型上的表现。",
        )
        + "</p>"
    )


def sensitivity(group):
    def gap(g):
        _, a, b, _ = counts(g)
        return 100 * (a - b) / len(g)

    values = [
        gap([r for r in group if family(r["id"]) != i]) for i in {family(r["id"]) for r in group}
    ]
    return gap(group), min(values), max(values)


def speech_changes(groups, t):
    changes = []
    for product, key in zip(NAMES, ("sky", "free"), strict=True):
        for before, after in [(True, False), (False, True)]:
            links = []
            for typed, spoken in zip(*groups, strict=True):
                if (typed[key] == 1) == before and (spoken[key] == 1) == after:
                    links.append(
                        f'<li>{typed["id"]}　<a href="{case_link(typed)}">{t("text", "文字")}</a> · <a href="{case_link(spoken)}">{t("speech", "语音")}</a></li>'
                    )
            label = t("Text only", "仅文字满分") if before else t("Speech only", "仅语音满分")
            changes.append(
                f"<details><summary>{product} · {label} ({len(links)})</summary><ul>{''.join(links)}</ul></details>"
            )
    return "".join(changes)


def detail(r, t):
    glide = []
    if "glide" in r:
        glide = [
            [
                "Glide",
                r["glide"] if r["glide_done"] else "—",
                f"{r['glide_ms'] / 1000:.2f} s",
                t("Graded", "已评分") if r["glide_done"] else t("Unfinished", "未完成"),
            ]
        ]
    grades = table(
        [t("Product", "产品"), t("Raw reward", "原始分"), t("Time", "用时"), t("Result", "结果")],
        [
            ["Skydive", r["sky"], f"{r['sky_ms'] / 1000:.2f} s", t("Graded", "已评分")],
            [
                "Freefall",
                r["free"] if r["done"] else "—",
                f"{r['free_ms'] / 1000:.2f} s",
                esc(r["status"]),
            ],
            *glide,
        ],
    )
    notes = (
        "<h2>"
        + t("Freefall input", "Freefall 接收到的指令")
        + "</h2><p>"
        + esc(r["heard"])
        + "</p>"
    )
    if r["audio"]:
        notes += "<p>WAV · SHA-256<br>" + r["audio"] + "</p>"
    for key, label in [
        ("approvals", t("Confirmation decisions", "确认记录")),
        ("actions", t("Freefall events in seconds", "Freefall 操作与时间（秒）")),
    ]:
        notes += (
            "<h2>"
            + label
            + "</h2><pre>"
            + esc(json.dumps(r[key], ensure_ascii=False, indent=2))
            + "</pre>"
        )
    notes += (
        "<p>"
        + t(
            "The native driver records the final page grade and elapsed time. Skydive’s internal plan is unavailable.",
            "原生驱动记录网页判分和用时，无法读取 Skydive 内部计划。",
        )
        + "</p>"
    )
    if glide:
        notes += "<p>" + t(
            "Glide was driven the same way. Only the grade and the elapsed time were kept.",
            "Glide 以同样方式运行，只保留判分和用时。",
        )
        if r["glide_prompt"] != r["prompt"]:
            notes += " " + t(
                f"Its Mac displayed this task as “{esc(r['glide_prompt'])}”",
                f"它所在的 Mac 把这道题显示为“{esc(r['glide_prompt'])}”",
            )
        notes += "</p>"
    return {
        "lead": '<a href="tasks.html">← '
        + t("All tasks", "全部任务")
        + f"</a><h1>{r['id']} · {r['arm']}</h1><p>{esc(r['prompt'])}</p>",
        "comparison": grades,
        "notes": notes,
    }


def sections(rows, t, digest, profiles):
    labels = t(["Text", "Speech"], ["文字", "语音"])
    groups = [[r for r in rows if r["arm"] == arm] for arm in ARMS]
    glide = "glide" in rows[0]
    summary = []
    figures = []
    changes = []
    diagnostics = []
    winners = []
    for label, group in zip(labels, groups, strict=True):
        both, a, b, neither = counts(group)
        n = len(group)
        totals = (both + a, both + b)
        bars = [
            charts.Bar.rate(name, k, n, "tasks.html") for name, k in zip(NAMES, totals, strict=True)
        ]
        if glide:
            bars.append(
                charts.Bar.rate("Glide", sum(r["glide"] == 1 for r in group), n, "tasks.html")
            )
        figures.append(
            charts.ranked_bars(
                bars, title=label, caption=t("Full credit · 130 tasks", "满分题数 · 共 130 题")
            )
        )
        summary.append([label, *[f"{k}/{n} ({k / n:.1%})" for k in totals], both, a, b, neither])
        diagnostics.append(
            [
                label,
                sum(not r["done"] for r in group),
                sum(bool(r["approvals"]) for r in group),
                sum(0 < r["sky"] < 1 for r in group),
                sum(r["done"] and 0 < r["free"] < 1 for r in group),
            ]
        )
        for i, key in enumerate(("sky", "free")):
            cases = [r for r in group if r[key] == 1 and r[("free", "sky")[i]] != 1]
            winners.append(
                f"<h3>{label} · {NAMES[i]} ({len(cases)})</h3>"
                + " · ".join(f'<a href="{case_link(r)}">{r["id"]}</a>' for r in cases)
            )
    for name, key in zip(NAMES, ("sky", "free"), strict=True):
        outcomes = Counter((x[key] == 1, y[key] == 1) for x, y in zip(*groups, strict=True))
        changes.append(
            [
                name,
                outcomes[True, True],
                outcomes[True, False],
                outcomes[False, True],
                outcomes[False, False],
            ]
        )
    matrix = table(
        [
            t("Input", "输入"),
            *NAMES,
            t("Both", "双方满分"),
            t("Skydive only", "仅 Skydive 满分"),
            t("Freefall only", "仅 Freefall 满分"),
            t("Neither", "均未满分"),
        ],
        summary,
    )
    movement = table(
        [
            t("Product", "产品"),
            t("Both inputs", "两组满分"),
            t("Text only", "仅文字"),
            t("Speech only", "仅语音"),
            t("Neither", "均未满分"),
        ],
        changes,
    )
    deltas = [sensitivity(g) for g in groups]
    headline = t(
        f"The Skydive minus Freefall gap was {deltas[0][0]:+.1f} percentage points for text and {deltas[1][0]:+.1f} for speech.",
        f"按满分率计算，Skydive 与 Freefall 的差值在文字组为 {deltas[0][0]:+.1f} 个百分点，在语音组为 {deltas[1][0]:+.1f} 个百分点。",
    )
    robustness = (
        "<h2>"
        + t("How much does the task mix matter?", "题目构成对差距有多大影响？")
        + "</h2><p>"
        + t(
            "Each row shows the full-credit gap in percentage points, then its range when one of seven task families is omitted in turn. All runs use one seed. The range describes sensitivity to task selection.",
            "表中先列出双方满分率之差，再依次去掉七类任务中的一类，列出剩余任务的最小和最大差值。单位为百分点。全套任务只测一个种子，范围反映题目构成的影响。",
        )
        + "</p>"
        + table(
            [
                t("Input", "输入"),
                "Skydive − Freefall",
                t("Minimum", "最小值"),
                t("Maximum", "最大值"),
            ],
            [[label, *[f"{x:+.1f}" for x in ds]] for label, ds in zip(labels, deltas, strict=True)],
        )
    )
    split = "".join(
        f"<h3>{label}</h3>" + breakdown(g, t) + timing(g, t)
        for label, g in zip(labels, groups, strict=True)
    )
    yield {
        "lead": "<small>LiveStage　/　MINIWOB++　/　CHROME</small><h1>"
        + t(
            "Skydive, Freefall and Glide on 130 browser tasks"
            if glide
            else "Skydive and Freefall on 130 browser tasks",
            "Skydive、Freefall 与 Glide 的 130 道浏览器任务对比"
            if glide
            else "Skydive 与 Freefall 的 130 道浏览器任务对比",
        )
        + "</h1><p>"
        + headline
        + " "
        + t(
            "Each product attempted every task twice, once by text and once by speech. The instruction remained visible. Only a final page reward of 1 earns a pass.",
            "每款产品分别以文字和语音完成同一套英文任务。页面始终显示题目，只有网页给出满分才算通过。",
        )
        + "</p>",
        "core-comparison": charts.charts(*figures)
        + matrix
        + (glide_overview(groups, labels, t) if glide else ""),
        "summary": "<h2>"
        + t("Which tasks changed with speech?", "换成语音后，哪些题的结果变了？")
        + "</h2>"
        + movement
        + speech_changes(groups, t)
        + robustness,
        "findings": "<h2>"
        + t("Results by interaction", "按操作类型查看结果")
        + "</h2><p>"
        + t(
            "Expand a group for individual trials. Skydive times include command delivery. Freefall times start after transcription and page setup. Compare timing within each product.",
            "展开各组可查看单题。Skydive 用时包含发送指令，Freefall 从转写和页面准备完成后开始计时。用时适合在同一产品内比较。",
        )
        + "</p>"
        + split,
    }
    yield {
        "lead": "<h1>" + t("Task explorer", "逐题对比") + "</h1>",
        "inventory": task_view(rows, t),
    }
    yield {
        "lead": "<h1>" + t("Where the products disagree", "只有一方拿到满分的任务") + "</h1>",
        "summary": matrix,
        "findings": "".join(winners),
        "notes": "<p>"
        + t(
            "Each link opens both rewards and the available action trace. Partial credit is shown on the case page.",
            "点击题名可查看双方原始分和已记录的操作。部分得分保留在单题页。",
        )
        + "</p>",
    }
    yield {
        "lead": "<h1>MiniWoB++</h1>",
        "definition": '<a href="https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457">MiniWoB++ · 63ef788</a> · English · seed 1',
        "inventory": table(
            [t("Task", "任务"), *labels],
            [
                [esc(a["prompt"]), *[f'<a href="{case_link(r)}">{r["id"]}</a>' for r in (a, b)]]
                for a, b in zip(*groups, strict=True)
            ],
        ),
    }
    yield {
        "lead": "<h1>" + t("How the products ran", "测试条件") + "</h1>",
        "protocol": table(
            [t("Product", "产品"), t("Build or model", "版本或模型"), *labels],
            [
                [
                    "Skydive",
                    esc(profiles["sky"]["typed"]["build"]),
                    t("Follow the visible task", "按屏幕指令操作"),
                    t(
                        "Scope prompt and WAV through BlackHole",
                        "通过 BlackHole 播放范围提示和录音",
                    ),
                ],
                [
                    "Freefall",
                    esc(profiles["free"]["typed"]["model"]),
                    t("Page instruction via Responses", "通过 Responses 输入题目"),
                    "Whisper small → Responses",
                ],
                *(
                    [
                        [
                            "Glide",
                            esc(profiles["glide"]["typed"]["build"][:7]),
                            t("Follow the visible task", "按屏幕指令操作"),
                            t(
                                "Scope prompt and WAV through BlackHole",
                                "通过 BlackHole 播放范围提示和录音",
                            ),
                        ]
                    ]
                    if glide
                    else []
                ),
            ],
        ),
        "notes": "<p>"
        + t(
            "Chrome opened a fresh local simulation at 200% zoom with a 65-second episode. Skydive controlled the desktop. Freefall sent actions to a headless page through its safety gate. Confirmation applied only to the simulated page. Both products could see the instruction. Speech results therefore reflect a combination of listening and screen use. Freefall could make up to 16 planning turns. Timers cover individual attempts.",
            "Chrome 每次打开新的本地模拟页，缩放 200%，单题限时 65 秒。Skydive 控制桌面，Freefall 经安全检查向无头浏览器发送操作，确认仅适用于模拟页。双方都能看到题目，因此语音成绩同时受听取指令和屏幕操作影响。Freefall 最多规划 16 轮，计时只覆盖本次作答。",
        )
        + "</p>"
        + (
            "<p>"
            + t(
                "Glide controlled the desktop of a separate Mac (Apple M5, macOS 27.2) on 2026-12-23. The lid was closed and a virtual display supplied the screen. Glide received the same fixed instruction and recordings as Skydive. For icons without text it also reads their names in the page code, such as trash, which a person looking at the screen would not see.",
                "Glide 于 2026-12-23 在另一台 Mac（Apple M5，macOS 27.2）上控制桌面，合盖运行，画面来自虚拟显示器。它收到的固定指令和录音与 Skydive 相同。遇到没有文字的图标，它还会读取网页代码里的名称，例如 trash，这是只看屏幕得不到的线索。",
            )
            + "</p>"
            if glide
            else ""
        ),
    }
    yield {
        "summary": "<h1>"
        + t("Grade audit", "评分核查")
        + "</h1>"
        + table(
            [
                t("Input", "输入"),
                t("Freefall unfinished", "Freefall 未完成"),
                t("Confirmation requested", "请求确认"),
                t("Skydive partial", "Skydive 部分得分"),
                t("Freefall partial", "Freefall 部分得分"),
            ],
            diagnostics,
        ),
        "notes": "<p>"
        + t(
            "Each task has one retained result per product and input. Missing page grades count as misses. We retried recording, navigation and provider errors that left no result. Early runs also retried some Freefall responses cut short at 600 tokens. The number of such retries is unknown. The final runner counts those cutoffs as misses. Adapter revisions varied during collection. These scores describe one seed and include recovery attempts. Freefall transcribed speech before its task clock started, so elapsed times cannot be compared directly.",
            "每题按产品和输入方式各保留一条结果，页面未判分计为未通过。录音、页面跳转或服务异常导致结果缺失时会补跑。早期程序也补跑过部分触及 Freefall 600 token 上限的题目，次数无法追溯。最终版本将这类截断计为未通过。采集期间适配器有更新。本表只覆盖一个随机种子，包含补跑结果。Freefall 在任务计时前完成转写，双方耗时不宜直接比较。",
        )
        + "</p>",
    }
    yield {
        "commands": "<h1>"
        + t("Rebuild the report", "复算报告")
        + '</h1><a href="paired.json">paired.json</a> · SHA-256<br>'
        + digest
        + "<pre>sh scripts/setup-standalone.sh\n.venv/controller/bin/python -I -m livestage.paired paired.json report</pre>",
        "notes": '<a href="https://github.com/lexmount/livestage">LiveStage</a> · <a href="https://github.com/lexmount/livestage/releases">WAV</a>',
    }
    yield {
        "history": "<h1>"
        + t("Standalone edition", "独立运行版")
        + "</h1><p>"
        + t(
            "Both products used Chrome. The earlier Safari and Chrome comparison used a different Freefall provider. Its grades are excluded.",
            "本版两款产品均使用 Chrome。此前 Safari 与 Chrome 对照采用了另一种 Freefall 模型接入方式，旧成绩未计入本版。",
        )
        + "</p>"
    }
