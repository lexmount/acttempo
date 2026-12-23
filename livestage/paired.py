"""Build a standalone, offline MiniWoB++ report from public paired evidence."""

import argparse
import hashlib
import json
import re
from collections import Counter
from html import escape as esc
from pathlib import Path

from bs4 import BeautifulSoup
from harness.reporting import charts, explorer, shell, style
from harness.reporting.templates import Page, TrackTemplate, Variant, check_page, compose

ARMS = ("typed", "audio")
NAMES = ("Skydive", "Freefall")
PAGES = tuple(
    Page(role, role, path + ".html", title)
    for role, path, title in [
        ("home", "index", "Overview"),
        ("results", "tasks", "Task explorer"),
        ("interpretation", "findings", "Findings"),
        ("datasets", "data", "Dataset"),
        ("methodology", "methods", "Methods"),
        ("review", "review", "Audit"),
        ("reproduce", "reproduce", "Reproduce"),
        ("changes", "changes", "Editions"),
    ]
)
TEMPLATE = TrackTemplate("computer-use", 1, (Variant("paired", 1, PAGES),))
FIELDS = set(
    "id arm prompt sky_prompt heard sky free done status confirmations clicks actions loads audio sky_ms free_ms previous retry".split()
)


def validate(rows):
    prompts = {}
    seen = set()
    for r in rows:
        if set(r) != FIELDS:
            raise ValueError("Unexpected evidence fields")
        key, arm = r["id"], r["arm"]
        expected = r["prompt"]
        if key == "enter-time":
            expected = expected.replace("8:04 PM", "20:04")
        if (
            arm not in ARMS
            or not re.fullmatch("[a-z0-9-]+", key)
            or (arm, key) in seen
            or not expected
            or r["sky_prompt"] != expected
            or prompts.setdefault(key, r["prompt"]) != r["prompt"]
            or (arm == "typed" and (r["heard"] != r["prompt"] or r["audio"] is not None))
            or (arm == "audio" and not re.fullmatch("[a-f0-9]{64}", r["audio"] or ""))
        ):
            raise ValueError(f"Mismatched input {arm}/{key}")
        seen.add((arm, key))
        if (
            any(type(r[k]) not in (float, int) or not -1 <= r[k] <= 1 for k in ("sky", "free"))
            or type(r["done"]) is not bool
            or type(r["previous"]) is not bool
            or r["retry"]
            not in ("none", "confirmation", "confirmation/error", "confirmation/timeout", "timeout")
            or (r["retry"] == "none" and (r["previous"] != (r["free"] == 1) or r["confirmations"]))
            or (r["retry"] != "none" and r["previous"])
            or r["status"] not in ("graded", "timeout", "max_turns", "done", "asked", "stopped")
            or (r["status"] == "graded" and not r["done"])
            or (r["free"] == 1 and not r["done"])
            or any(
                type(r[k]) is not int or r[k] < 0
                for k in ("confirmations", "sky_ms", "free_ms", "loads")
            )
        ):
            raise ValueError(f"Invalid trial {arm}/{key}")
    if len(seen) != 260 or len(prompts) != 130:
        raise ValueError("Need all 130 tasks in both arms")


def counts(rows):
    c = Counter((r["sky"] == 1, r["done"] and r["free"] == 1) for r in rows)
    return [c[True, True], c[True, False], c[False, True], c[False, False]]


def table(headers, rows):
    return shell.table(headers, [shell.cells(map(str, row)) for row in rows], sortable=False)


def case_link(r):
    return f"{r['arm']}-{r['id']}.html"


def task_view(rows, t, *, modes=None):
    labels = explorer.Labels(
        t("Compare the same tasks", "逐题比较"),
        t(
            "Select a score to inspect both runs. The default shows disagreements.",
            "点击得分查看双方操作。默认显示只有一方满分的题。",
        ),
        t("Task", "任务"),
        t("Baseline", "基准"),
        t("Compare", "对比"),
        t("Outcome", "结果"),
        t("All", "全部"),
        dict(
            zip(
                explorer.RELATIONS,
                [
                    t("Different", "结果不同"),
                    t("Baseline only", "仅基准满分"),
                    t("Comparison only", "仅对比方满分"),
                    t("Both", "双方满分"),
                    t("Neither", "均未满分"),
                ],
                strict=True,
            )
        ),
    )
    tasks = []
    for r in rows:
        outcomes = {}
        for k in ("sky", "free"):
            value = r[k]
            label = str(value) if k == "sky" or r["done"] else t("Unfinished", "未完成")
            outcomes[k] = explorer.Outcome("pass" if value == 1 else "fail", label, case_link(r))
        tasks.append(
            explorer.Task(
                f'<a href="{case_link(r)}">{esc(r.get("label", r["id"]))}</a> · {r["arm"]}',
                outcomes,
                {"arm": r["arm"]},
                r.get("label", r["id"]),
            )
        )
    return explorer.same_task_explorer(
        "pairs",
        [explorer.Participant("sky", NAMES[0]), explorer.Participant("free", NAMES[1])],
        tasks,
        baseline="sky",
        labels=labels,
        filters=[
            explorer.Filter(
                "arm",
                t("Category", "类别")
                if modes and rows and "label" in rows[0]
                else t("Event", "事件")
                if modes
                else t("Input", "输入"),
                [
                    ("", labels.any),
                    *(modes or [("typed", t("Text", "文字")), ("audio", t("Speech", "语音"))]),
                ],
            )
        ],
    )


CSS = """
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 system-ui,sans-serif}
main,footer{max-width:1100px;margin:auto;padding:26px 20px}a{color:var(--accent);text-underline-offset:3px}
h1{font-size:clamp(29px,4vw,45px);letter-spacing:-.035em;line-height:1.16;margin:.5em 0}
h2{margin:1.45em 0 .4em;line-height:1.3}p{max-width:78ch}small,footer{color:var(--muted)}
[data-slot=lead] p{font-size:19px}.scroll,pre{overflow:auto;max-width:100%}
table{width:100%;border-collapse:collapse;background:var(--panel)}th,td{padding:12px;text-align:left;border-bottom:1px solid var(--line)}
th{background:var(--panel2)}pre{padding:16px;background:var(--panel);white-space:pre-wrap;overflow-wrap:anywhere}
.filters{display:flex;gap:18px;align-items:center;flex-wrap:wrap;margin:18px 0}
select{padding:7px}fieldset{border:1px solid var(--line)}.pass{color:var(--good)}.fail{color:var(--bad)}
main{overflow-wrap:anywhere}.outcome-pill{font-weight:700}.comparison-count{font-size:20px}
[hidden]{display:none!important}footer{border-top:1px solid var(--line)}
@media(max-width:650px){th,td{padding:6px;font-size:13px}main{padding:16px}}
"""


def detail(r, t):
    scores = table(
        [
            t("Product", "产品"),
            t("Raw reward", "原始分"),
            t("Elapsed", "耗时"),
            t("End state", "结束状态"),
        ],
        [
            ["Skydive", r["sky"], f"{r['sky_ms'] / 1000:.2f} s", t("graded", "已评分")],
            [
                "Freefall",
                r["free"] if r["done"] else "—",
                f"{r['free_ms'] / 1000:.2f} s",
                r["status"],
            ],
        ],
    )

    def trace(key):
        return "<pre>" + esc(json.dumps(r[key], ensure_ascii=False)) + "</pre>"

    return {
        "lead": f'<a href="tasks.html">← {t("All tasks", "全部任务")}</a><h1>{r["id"]} · {r["arm"]}</h1><p>{esc(r["prompt"])}</p>',
        "comparison": scores,
        "notes": f"<h2>Skydive · Safari</h2><p>{esc(r['sky_prompt'])}</p>{t('Trusted clicks [ms, x, y]', '页面点击 [毫秒, x, y]')}"
        + trace("clicks")
        + f"<h2>Freefall · Chrome</h2><p>{esc(r['heard'])}</p>{t('Confirmations', '确认次数')} · {r['confirmations']} · {t('Events [s, action]', '操作 [秒, 事件]')}"
        + trace("actions")
        + "<p>"
        + t("Retry reason", "补跑原因")
        + " · "
        + r["retry"]
        + "</p>"
        + (f"<p>WAV · SHA-256<br>{r['audio']}</p>" if r["audio"] else "")
        + '<a href="methods.html">'
        + t("How the clocks differ", "计时差异")
        + "</a>",
    }


def family(key):
    for i, prefix in enumerate(
        (
            ("email-", "social-", "phone-book"),
            (
                "drag-",
                "draw-",
                "resize-",
                "chase-",
                "moving-",
                "hover-",
                "highlight-",
                "bisect-",
                "circle-",
                "find-midpoint",
                "right-angle",
            ),
            (
                "book-",
                "choose-date",
                "daily-",
                "enter-date",
                "enter-time",
                "buy-ticket",
                "order-food",
            ),
            (
                "enter-",
                "login-",
                "form-",
                "focus-",
                "text-",
                "copy-",
                "use-auto",
                "terminal",
                "unicode-",
            ),
            (
                "count-",
                "find-",
                "read-",
                "simple-",
                "visual-",
                "guess-",
                "odd-",
                "generate-",
                "ascending-",
                "grid-",
                "tic-",
                "simon-",
                "identify-",
            ),
            ("click-", "choose-", "use-", "scroll-", "button-", "number-", "navigate-"),
        )
    ):
        if key.startswith(prefix):
            return i
    return 6


def breakdown(rows, t):

    labels = t(
        [
            "Inbox and social",
            "Pointer precision",
            "Dates and bookings",
            "Text and forms",
            "Reasoning and recall",
            "Controls and navigation",
            "Other workflows",
        ],
        [
            "收件箱与社交",
            "指针精度",
            "日期与预订",
            "文本与表单",
            "推理与记忆",
            "控件与导航",
            "其他流程",
        ],
    )
    groups = [[r for r in rows if family(r["id"]) == i] for i in range(len(labels))]
    result = []
    details = []
    for label, group in zip(labels, groups, strict=True):
        if not group:
            continue
        both, a, b, neither = counts(group)
        result.append([label, len(group), both + a, both + b, both, a, b, neither])
        links = " · ".join(f'<a href="{case_link(r)}">{esc(r["id"])}</a>' for r in group)
        details.append(f"<details><summary>{label} · {len(group)}</summary>{links}</details>")
    return table(
        [
            t("Task family", "任务类别"),
            "N",
            *NAMES,
            t("Both", "都通过"),
            t("Skydive only", "仅 Skydive"),
            t("Freefall only", "仅 Freefall"),
            t("Neither", "都未通过"),
        ],
        result,
    ) + "".join(details)


def timing(rows, t):
    from math import ceil
    from statistics import mean

    values = []
    for label, group in [
        (t("All", "全部"), rows),
        (
            t("Both passed", "共同成功"),
            [r for r in rows if r["done"] and r["free"] == r["sky"] == 1],
        ),
    ]:
        if not group:
            continue
        for name, key in zip(NAMES, ("sky_ms", "free_ms"), strict=True):
            xs = sorted(r[key] / 1000 for r in group)
            values.append(
                [
                    label,
                    name,
                    len(xs),
                    *[
                        f"{v:.2f}"
                        for v in (
                            mean(xs),
                            xs[ceil(len(xs) * 0.5) - 1],
                            xs[ceil(len(xs) * 0.95) - 1],
                        )
                    ],
                ]
            )
    return table(
        [
            t("Cohort", "样本"),
            t("Product", "产品"),
            "N",
            t("Mean (s)", "均值（秒）"),
            "P50 (s)",
            "P95 (s)",
        ],
        values,
    )


def analysis(rows, t):
    title = t("Where the gap opens", "差距集中在哪些任务")
    intro = t(
        "LiveStage groups tasks by their main interaction. Expand a family to inspect every paired run. Times cover the retained attempt, including speech playback where applicable. Earlier retries are excluded. Percentiles use nearest rank.",
        "LiveStage 按主要操作为每道题分组，展开即可查看组内全部记录。耗时按最终计分的一次运行统计，语音组包含播放时间，不累加此前的重试。百分位按最近秩计算。",
    )
    text = f"<h2>{title}</h2><p>{intro}</p>"
    for arm, label in zip(ARMS, t(["Text", "Speech"], ["文字", "语音"]), strict=True):
        group = [r for r in rows if r["arm"] == arm]
        text += f"<h3>{label}</h3>" + breakdown(group, t) + timing(group, t)
    return text


def sections(rows, t, digest):
    inputs = [t("Text", "文字"), t("Speech", "语音")]
    groups = [[r for r in rows if r["arm"] == arm] for arm in ARMS]
    headings = [
        t("Input", "输入"),
        *NAMES,
        t("Both", "双方满分"),
        t("Skydive only", "仅 Skydive"),
        t("Freefall only", "仅 Freefall"),
        t("Neither", "均未满分"),
    ]

    def summary(group):
        both, a, b, neither = counts(group)
        return [f"{k}/{len(group)} ({k / len(group):.1%})" for k in (both + a, both + b)] + [
            both,
            a,
            b,
            neither,
        ]

    def matrix(groups):
        return table(
            headings, [[label, *summary(g)] for label, g in zip(inputs, groups, strict=True)]
        )

    figures = []
    differences = []
    changes = []
    highlight = ""
    for label, g in zip(inputs, groups, strict=True):
        both, a, b, _ = counts(g)
        bars = [
            charts.Bar.rate(name, n, len(g), "tasks.html")
            for name, n in zip(NAMES, [both + a, both + b], strict=True)
        ]
        figures.append(
            charts.ranked_bars(
                bars,
                title=label,
                caption=t("Full credit · 130 tasks", "满分题数 · 共 130 题"),
            )
        )
        differences.append(
            [
                label,
                f"{100 * (a - b) / len(g):+.1f} pp",
                a + b,
                sum(r["previous"] for r in g),
                both + b,
                sum(bool(r["confirmations"]) for r in g),
            ]
        )
        changes.append(
            [
                label,
                *[
                    sum((r["previous"], r["free"] == 1) == pair for r in g)
                    for pair in ((True, True), (False, True), (True, False), (False, False))
                ],
            ]
        )
        highlight += f"<h2>{label}</h2>"
        for name, x, y in [("Skydive", "sky", "free"), ("Freefall", "free", "sky")]:
            wins = [r for r in g if r[x] == 1 and r[y] != 1]
            links = " · ".join(f'<a href="{case_link(r)}">{r["id"]}</a>' for r in wins)
            highlight += f"<details><summary>{name} {t('only', '独得满分')} ({len(wins)})</summary>{links}</details>"
    transition = []
    by_key = {(r["id"], r["arm"]): r for r in rows}
    for key, name in zip(("sky", "free"), NAMES, strict=True):
        c = Counter((r[key] == 1, by_key[r["id"], "audio"][key] == 1) for r in groups[0])
        transition.append([name, c[True, True], c[True, False], c[False, True], c[False, False]])
    yield {
        "lead": "<small>LiveStage　/　MINIWOB++　/　2026-12-17</small><h1>"
        + t(
            "Skydive and Freefall on 130 browser tasks",
            "Skydive 与 Freefall 的 130 道浏览器任务对比",
        )
        + "</h1><p>"
        + t(
            "Each product tackled the same English tasks twice, once with text and once with speech. The instruction stayed visible. A pass required full credit from the page.",
            "两款产品各做两遍同一套英文题，一遍文字、一遍语音。页面始终显示题目，只有网页评分器给出满分才算通过。",
        )
        + "</p>",
        "core-comparison": charts.charts(*figures) + matrix(groups) + analysis(rows, t),
        "summary": "<h2>"
        + t("Where the products diverged", "差距来自哪些题")
        + "</h2>"
        + table(
            [
                t("Input", "输入"),
                "Skydive − Freefall",
                t("Disagreements", "只有一方通过"),
                t("Freefall before", "原配置通过"),
                t("Freefall now", "新配置通过"),
                t("Asked to confirm", "触发确认的题数"),
            ],
            differences,
        ),
        "findings": "<p>"
        + t(
            "Freefall kept unaffected results. Tasks interrupted by an unanswered confirmation or a timeout received a fresh attempt. The same Skydive observations anchor both comparisons. Browser and timing differences limit the comparison to these configurations.",
            "Freefall 保留其他题目的原始成绩，只重测等待确认或超时的题。两版对照使用同一组 Skydive 记录。浏览器和计时不同，结论仅适用于本次配置。",
        )
        + '</p><a href="findings.html">'
        + t("Read the analysis →", "查看差异分析 →")
        + "</a>",
    }
    yield {
        "lead": "<h1>" + t("Task explorer", "逐题对比") + "</h1>",
        "inventory": "<label>"
        + t("Find a task by name", "按题名查找")
        + ' <input type="search" id="query" list="names"></label><datalist id="names">'
        + "".join(f'<option value="{r["id"]}"></option>' for r in groups[0])
        + '</datalist><span id="matches"></span><script>document.getElementById("query").oninput=function(){const result=document.getElementById("matches");result.replaceChildren();if(!Array.from(this.list.options).some(o=>o.value===this.value))return;for(const arm of ["typed","audio"]){const a=document.createElement("a");a.href=arm+"-"+this.value+".html";a.textContent=" · "+arm;result.append(a)}}</script>'
        + task_view(rows, t),
    }
    yield {
        "lead": "<h1>"
        + t("What changed for Freefall?", "响应确认后，Freefall 的表现怎么变了？")
        + "</h1><p>"
        + t(
            "The original adapter left confirmation requests unanswered. In the affected tasks Freefall could now proceed on the isolated page. Keyboard mapping also changed and the planner made fresh decisions. Only failed tasks qualified for retries. The updated rate reflects that selection and cannot isolate the effect of confirmation.",
            "首轮适配器没有响应确认请求。第二轮允许 Freefall 在题目页内继续操作，同时修正了键盘映射。只有失败题获得了额外机会。分数变化同时受到重新规划和选择性补测影响。",
        )
        + "</p>",
        "summary": table(
            [
                t("Input", "输入"),
                t("Passed twice", "两次通过"),
                t("Gained", "新通过"),
                t("Lost", "新失败"),
                t("Failed twice", "两次失败"),
            ],
            changes,
        ),
        "findings": "<h2>"
        + t("Which scores were replaced?", "哪些成绩被替换？")
        + "</h2><p>"
        + t(
            "Confirmation means the first run stopped at the adapter. A suffix identifies an error or timeout on the repeat. The next complete attempt replaces that result regardless of score.",
            "confirmation 表示首轮等待确认。斜线后标明重测时发生的服务错误或超时。再次执行后直接采用该次结果，不取最高分。",
        )
        + "</p>"
        + table(
            [t("Reason", "原因"), *inputs, t("Full credit", "满分数")],
            [
                [
                    reason,
                    *[sum(r["retry"] == reason for r in g) for g in groups],
                    sum(r["retry"] == reason and r["free"] == 1 for r in rows),
                ]
                for reason in sorted({r["retry"] for r in rows})
            ],
        )
        + "<h2>"
        + t("Where only one product passed", "只有一方通过的题目")
        + "</h2>"
        + highlight
        + "<h2>"
        + t("Does speech change which tasks pass?", "换成语音后，哪些结果发生变化？")
        + "</h2>"
        + table(
            [
                t("Product", "产品"),
                t("Both inputs", "两种输入都通过"),
                t("Text only", "仅文字"),
                t("Speech only", "仅语音"),
                t("Neither", "都没通过"),
            ],
            transition,
        )
        + "<p>"
        + t(
            "The prompt stayed on screen, so a correct action can coexist with a transcription mistake. The difference between columns measures a change in the whole setup, including playback time.",
            "题目一直显示在屏幕上，即使转写有误，产品也可能点对。两列差异包含播放耗时等因素，无法单独衡量语音识别。",
        )
        + "</p>",
        "notes": "<h2>"
        + t("How strict is full credit?", "满分要求有多严？")
        + '</h2><p><a href="audio-button-delay.html">button-delay</a> · '
        + t(
            "The page requests a one-second delay and allows less than 15% timing error. Compare the two recorded clicks with the reward. A partial reward and a timeout both count as a miss.",
            "题目要求两次点击间隔一秒，满分要求误差小于 15%。逐题记录可对照点击时间和原始分。部分得分和超时都算未通过。",
        )
        + "</p>",
    }
    yield {
        "lead": "<h1>MiniWoB++</h1>",
        "definition": '<a href="https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457">'
        + t("Task source", "题库源码")
        + "</a><p>"
        + t(
            "130 task types, one seeded instance each. Text and speech reuse the same instances. Differences across inputs are descriptive. These 260 pairs do not represent 260 distinct tasks.",
            "130 种任务，每种只测一个固定实例。两种输入使用同一组题，260 组对比对应 130 道不同题目。",
        )
        + "</p>",
        "inventory": table(
            [t("Task", "题目"), *inputs],
            [
                [esc(r["id"])]
                + [
                    f'<a href="{arm}-{r["id"]}.html">{label}</a>'
                    for arm, label in zip(ARMS, inputs, strict=True)
                ]
                for r in groups[0]
            ],
        ),
    }
    yield {
        "lead": "<h1>" + t("How each product ran", "两款产品的测试条件") + "</h1>",
        "protocol": table(
            [t("Setting", "条件"), *NAMES],
            [
                [t("Browser", "浏览器"), "Safari", "Chrome"],
                [
                    t("Input", "输入"),
                    t("Visible page", "可见页面"),
                    t("Task text and screenshots", "题目文本和截图"),
                ],
                [
                    t("Speech", "语音"),
                    t("Recording plus a scope reminder", "录音和操作范围提示"),
                    t("Local Whisper before page start", "页面开始前本地 Whisper 转写"),
                ],
                [
                    t("Clock", "计时"),
                    t("Page start to grade", "开始到评分"),
                    t("Planner start to exit", "规划开始到退出"),
                ],
                [t("Limit", "限制"), "65 s", "3 turns · 60 s · 65 s page"],
            ],
        ),
        "notes": "<p>"
        + t(
            "Both pages used seed 1 and 2× zoom. Skydive received live audio in Safari. Freefall used gpt-6.1-terra and a local executor. Retries used revision 9f629e4. Only confirmation requests on the original, ungraded Chrome page were accepted. Hard denials stayed active. Freefall sent no input to the host desktop. Elapsed times have different origins and should not be ranked.",
            "双方均使用种子 1 和两倍页面缩放。Skydive 在 Safari 中接收音频。Freefall 补测使用 9f629e4 版本，规划器和执行环境分别是 gpt-6.1-terra 和本地执行器。仅在原始 Chrome 题目页尚未评分时响应确认，保留强制禁止规则。Freefall 不向宿主桌面发送输入。计时起点不同，耗时不能直接排名。",
        )
        + "</p>",
    }
    yield {
        "summary": "<h1>"
        + t("Scoring audit", "评分核查")
        + "</h1><p>"
        + t(
            "All 520 observations were matched by task and input. The page supplied the grade. Independent human review covered 0/520. No partial credit was rounded up.",
            "520 条记录均按任务和输入方式配对。评分来自网页，独立人工复核为 0/520。部分得分不会向上取整。",
        )
        + "</p><h2>"
        + t("Excluding enter-time", "去掉 enter-time 后")
        + "</h2><p>Safari · 20:04　Chrome · 8:04 PM</p>"
        + matrix([[r for r in g if r["id"] != "enter-time"] for g in groups]),
        "notes": "<p>"
        + t(
            "Skydive recorded page clicks, not the full pointer path. An interrupted spoken drag-box session and an unsubmitted moving-items rehearsal are excluded. Each scored pair uses one saved result per product.",
            "Skydive 仅记录页面点击，未保留完整指针轨迹。剔除语音 drag-box 中断场次和未提交的 moving-items 试运行。每组比较只使用双方各一条评分记录。",
        )
        + "</p>"
        + table(
            [t("Freefall exit", "Freefall 结束状态"), *inputs],
            [
                [k, *[sum(r["status"] == k for r in g) for g in groups]]
                for k in sorted({r["status"] for r in rows})
            ],
        ),
    }
    yield {
        "commands": "<h1>"
        + t("Recompute the scores", "复算成绩")
        + '</h1><p><a href="paired.json">paired.json</a> · SHA-256<br>'
        + digest
        + '</p><a href="https://github.com/lexmount/livestage">LiveStage</a><pre>python -m pip install -r workflow.txt\npython -m livestage.paired paired.json report</pre>',
        "notes": "<p>"
        + t(
            "For each input, divide terminal rewards equal to 1 by 130. The file contains click events, Freefall actions, input text and recording hashes. Rebuilding the report makes no model calls.",
            "按输入分组，将最终原始分为 1 的题数除以 130。文件包含点击、Freefall 操作、输入文本和录音摘要。重建报告无需调用模型。",
        )
        + "</p>",
    }
    yield {
        "history": "<h1>"
        + t("Editions", "版本对照")
        + "</h1>"
        + table(
            [
                t("Input", "输入"),
                t("Freefall without replies", "未响应确认"),
                t("Freefall with replies", "响应确认"),
            ],
            [[d[0], d[3], d[4]] for d in differences],
        )
        + "<p>"
        + t(
            "Each column covers all 130 tasks. No recorded-plan replays enter either score.",
            "两列均覆盖全部 130 题。两组分数都没有计入计划回放。",
        )
        + "</p>"
    }


def build(source, output):
    raw = source.read_bytes()
    data = json.loads(raw)
    profiles = None
    action = isinstance(data, dict) and data.get("edition") in ("action-1", "fdb-action-1")
    desktop = isinstance(data, dict) and data.get("edition") in (
        "navigation-1",
        "settings-1",
        "chess-1",
        "reminders-1",
        "contacts-1",
        "notes-1",
        "music-1",
        "editor-1",
        "dock-1",
        "calculator-1",
        "notebooks-1",
        "finder-1",
        "quicktime-1",
        "transfers-1",
        "dialogs-1",
        "lookup-1",
        "assets-1",
        "cold-1",
        "authoring-1",
        "signin-1",
        "handoff-1",
        "feeds-1",
        "web-1",
        "sharing-1",
    )
    if isinstance(data, dict) and data.get("edition") == "macosworld-1":
        from . import desktop_overview

        desktop = desktop_overview.EDITION
        rows = desktop_overview.rows(data)
    elif desktop:
        from .desktop_report import pair

        rows = pair(data)
    elif isinstance(data, dict) and data.get("edition") == "fdb-acoustic-1":
        from . import acoustic_pair

        action = acoustic_pair.EDITION
        rows = acoustic_pair.rows(data)
    elif action:
        from .action_report import pair

        rows = pair(data, "fdb" if data["edition"] == "fdb-action-1" else "cekura")
    elif isinstance(data, dict):
        from .cohort import pair

        rows = pair(data)
        profiles = data["profiles"]
    else:
        rows = data
        validate(rows)
    digest = hashlib.sha256(raw).hexdigest()
    output.mkdir(parents=True, exist_ok=False)
    (output / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=en/index.html"><a href="en/index.html">English</a> · <a href="zh/index.html">中文</a>',
        encoding="utf-8",
    )
    (output / "template.json").write_text(
        json.dumps(
            (
                TrackTemplate(
                    "desktop" if desktop else "interaction", 1, (Variant("paired", 1, PAGES),)
                )
                if action or desktop
                else TEMPLATE
            ).record("paired")
        )
    )
    from .showcase import PLAYER_CSS, export

    sample = export(digest, output)
    for language, other in (("en", "zh"), ("zh", "en")):
        edition(output, language, other, rows, raw, digest, profiles, action, desktop, sample)
    (output / "report.css").write_text(style.STYLE + CSS + PLAYER_CSS, encoding="utf-8")
    (output / "explorer.js").write_text(explorer.SCRIPT, encoding="utf-8")


def edition(output, language, other, rows, raw, digest, profiles=None, action=False, desktop=False, sample=None):
    folder = output / language
    folder.mkdir()
    (folder / "paired.json").write_bytes(raw)

    def t(en, zh):
        return en if language == "en" else zh

    suite = "MiniWoB++"
    if desktop == "macosworld-1":
        from . import desktop_overview

        pages = desktop_overview.sections(rows, t, digest)
        render_detail = desktop_overview.detail
        stamp = "e2ca833"
        suite = "macOSWorld"
    elif desktop:
        from . import desktop_report

        pages = desktop_report.sections(rows, t, digest)
        render_detail = desktop_report.detail
        stamp = desktop_report.copy_for(rows[0]["edition"], t)[0]
        suite = "macOSWorld"
    elif action == "fdb-acoustic-1":
        from . import acoustic_pair

        pages = acoustic_pair.sections(rows, t, digest)
        render_detail = acoustic_pair.detail
        stamp = t("Playback interruption", "语音打断")
        suite = "Full-Duplex-Bench"
    elif action:
        from . import action_report

        pages = action_report.sections(rows, t, digest)
        render_detail = action_report.detail
        stamp = t("Action interruption", "操作打断")
        suite = rows[0]["source"]
    elif profiles:
        from . import cohort_report

        pages = cohort_report.sections(rows, t, digest, profiles)
        render_detail = cohort_report.detail
        stamp = "Standalone"
    else:
        pages = sections(rows, t, digest)
        render_detail = detail
        stamp = "2026-12-17"

    links = [
        (page.route, t(page.title, label))
        for page, label in zip(
            PAGES,
            ["概览", "逐题对比", "结果分析", "题库", "方法", "评分核查", "复算", "版本"],
            strict=True,
        )
    ]

    def emit(page, content):
        header = shell.header(
            language=language,
            brand="LiveStage",
            home="index.html",
            links=links,
            current=page.route,
            switch=(f"../{other}/{page.route}", other),
        )
        html = f'''<!doctype html><html lang="{language}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(page.title)} · Skydive × Freefall · {suite}</title>
<link rel="stylesheet" href="../report.css">{shell.HEAD_SCRIPT}</head>
<body>{header}<main data-page-role="{page.role}">{compose(page.role, content)}</main>
<footer><a href="https://livestage.lexmount.io/">LiveStage</a>　/　{suite}　·　{"" if action or desktop else "Seed 1　·　"}{stamp}　<a href="paired.json">JSON</a></footer>
<script src="../explorer.js"></script></body></html>'''
        document = BeautifulSoup(html, "html.parser")
        check_page(document, page)
        charts.check_charts(document, required=page.role == "home")
        (folder / page.route).write_text(html, encoding="utf-8")

    from . import budget

    retry_data = {}
    for page, content in zip(PAGES, pages, strict=True):
        if page.role == "home" and (action or desktop == "macosworld-1" or (profiles and not desktop)):
            from .performance import render as timing_table

            study_data = json.loads(raw)
            retry_data = study_data
            if action is True:
                from .action_report import outcomes

                study_data["outcomes"] = outcomes(rows)
            from .showcase import panel

            intro = panel(sample, language) if sample else ""
            if "prior_600" in study_data:
                intro += budget.summary(study_data, rows, t)
            content["findings"] = intro + timing_table(study_data, t) + content.get("findings", "")
        if page.role == "review" and (desktop == "macosworld-1" or action is True or (profiles and not desktop and not action)):
            from .failure_review import render

            study = "desktop" if desktop else "action" if action else "browser"
            content["notes"] = content.get("notes","") + render(rows, study, t)
            if "prior_600" in retry_data:
                content["notes"] += budget.review(retry_data, rows, t)
        emit(page, content)
    for r in rows:
        case_content = render_detail(r, t)
        if "prior_600" in retry_data and budget.retried(retry_data, r):
            case_content["notes"] = "<p>" + t(
                "Freefall reached the 600-token limit without full credit. This page shows the 4,096-token rerun. The original record is in prior_600 in paired.json.",
                "Freefall 初次触及 600 token 上限，未获满分。本页展示上限调至 4096 后的补测记录。原记录保存在 paired.json 的 prior_600 中。",
            ) + "</p>" + case_content.get("notes", "")
        emit(Page("case", "results", case_link(r), r["id"]), case_content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source, args.output)
