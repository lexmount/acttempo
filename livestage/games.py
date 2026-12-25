"""Offline grading of Game Bench's official seed-1 leaderboard details."""

import json
import re
from pathlib import Path

from harness.reporting import charts

from .paired import case_link, table

SOURCE = "https://yours.lexmount.com/artifact-site/s/ALJn_HAWlm4P"
GAMES = json.loads(Path(__file__).with_name("games.json").read_bytes())
GROUPS = {
    "reflexes": (10, "Reflexes", "反应躲避"),
    "control": (20, "Steady Control", "连续操控"),
    "multitasking": (28, "Many Things at Once", "多线应对"),
    "planning": (40, "Planning", "规划决策"),
    "aim": (50, "Aim and Touch", "精准手感"),
}


LIVE = "game-bench-live-1"
PAIRED = "game-bench-2"
COMMIT = "41527ffbd3991bb4e8936b626d0ff83b599c741d"
RESULTS = f"https://github.com/waple0820/skydive-game-bench/tree/{COMMIT}/results"
LABELS = {"skydive": "Skydive", "freefall": "Freefall", "glide": "Glide"}
REVISION = "ver_9e2c7730e6f44178b9e74fe0ec1c757e"
RULES = "dc3a515ce3b69d1cff105dc3aafb456daf7b8bb376758df417423b75d5240518"


def limit(i):
    return 600 if i == 50 else 180 if i <= 20 else 300 if 29 <= i <= 40 else 240


def read(data):
    if data.get("edition") == PAIRED:
        return compare(data)
    profile = dict(
        source=SOURCE,
        revision="ver_2f916896b8624ed7812dce2fba9616f0",
        product="Skydive (ChatGPT desktop app)",
        date="2026-12-23",
        language="zh",
        seed=1,
    )
    live = data.get("edition") == LIVE
    if live:
        if not isinstance(data.get("build"), str):
            raise ValueError("Invalid build")
        profile = dict(
            source=SOURCE,
            revision=REVISION,
            seed=1,
            language="en",
            product="Skydive",
            rules=RULES,
            mode="test",
        )
        if not re.fullmatch("[0-9]+", str(data.get("build", ""))) or not all(
            re.fullmatch("[a-f0-9]{64}", str(data.get(k, ""))) for k in ("video", "runner")
        ):
            raise ValueError("Missing run provenance")
    if type(data.get("seed")) is not int or any(data.get(k) != v for k, v in profile.items()):
        raise ValueError("Different Game Bench run")
    return merge(
        {"skydive": grade(data.get("rows"), live=live, timeouts=live)},
        str(data["build"]) if live else None,
    )


def compare(data):
    """One run per product, copied from the result files at a fixed Game Bench commit."""
    runs = data.get("runs")
    if (
        type(data.get("seed")) is not int
        or any(data.get(k) != v for k, v in dict(source=SOURCE, results=RESULTS, seed=1).items())
        or not isinstance(runs, dict)
        or list(runs) != list(LABELS)
    ):
        raise ValueError("Different Game Bench run")
    return merge({p: grade(run.get("rows"), timeouts=p != "skydive") for p, run in runs.items()})


def merge(runs, build=None):
    return [
        dict(
            id=str(i + 1),
            build=build,
            arm=next(key for key, (end, *_) in GROUPS.items() if i < end),
            names=names,
            runs={p: graded[i] for p, graded in runs.items()},
        )
        for i, names in enumerate(GAMES)
    ]


def grade(rows, *, live=False, timeouts=False):
    if not isinstance(rows, list) or len(rows) != len(GAMES):
        raise ValueError("Expected the complete Game Bench inventory")
    graded = []
    for i, (row, names) in enumerate(zip(rows, GAMES, strict=True), 1):
        if (
            not isinstance(row, dict)
            or type(row.get("id")) is not int
            or row["id"] != i
            or row.get("name") != names[0]
        ):
            raise ValueError(f"Wrong game at position {i}")
        # The public details show time and steps only for clears.
        result = row.get("result")
        if not isinstance(result, str):
            raise ValueError(f"Missing result for game {i}")
        if live:
            result = terminal(result, i)
        failure = re.fullmatch(r"(Gave up|Time up), (100|[1-9]?[0-9])% done", result)
        if failure and (timeouts or failure[1] == "Gave up"):
            credit = int(failure[2])
        else:
            clear = re.fullmatch(
                r"(?:([1-9][0-9]*):([0-5][0-9])|([0-9]{1,2}\.[0-9]) s), ([1-9][0-9]*) steps?",
                result,
            )
            if not clear:
                raise ValueError(f"Unknown outcome for game {i}")
            seconds = float(clear[3]) if clear[3] else int(clear[1]) * 60 + int(clear[2])
            if not 0 < seconds <= limit(i):
                raise ValueError(f"Invalid time for game {i}")
            credit = 200
        graded.append(dict(result=result, passed=credit == 200, hundredths=credit))
    return graded


def terminal(text, i):
    """Read only the final on-screen banner of the expected game."""
    lines = text.strip().splitlines()
    if (
        lines[:2] != [f"{i} / 50", GAMES[i - 1][0]]
        or "End test" not in lines
        or "Exit practice" in lines
    ):
        raise ValueError("Unexpected game or practice session")
    if lines[-2] in ("Time up", "Gave up"):
        return f"{lines[-2]}, {lines[-1]}"
    clear = re.fullmatch(r"Time (.+) · Steps ([0-9]+) · Misses [0-9]+", lines[-1])
    if lines[-2] == "Passed" and clear:
        return f"{clear[1]}, {clear[2]} steps"
    raise ValueError("Missing game outcome")


def products(rows):
    return list(rows[0]["runs"])


def points(rows, product="skydive"):
    return ((sum(r["runs"][product]["hundredths"] for r in rows) + 5) // 10) / 10


def cleared(rows, product):
    passed = sum(r["runs"][product]["passed"] for r in rows)
    return f"{passed}/{len(rows)} ({passed / len(rows):.1%})"


def outcome(run, t):
    if run["passed"]:
        return t("Cleared", "通关")
    label = t("Time up", "超时") if run["result"].startswith("Time up") else t("Gave up", "放弃")
    return label + f" ({run['hundredths']}%)"


def detail(r, t):
    runs = r["runs"].items()
    single = len(r["runs"]) == 1
    return dict(
        lead=f'<a href="tasks.html">{t("All games", "全部游戏")}</a><h1>{t(*r["names"])}</h1>',
        comparison=table(
            [t("Product", "产品"), t("Outcome", "结果"), t("Points", "得分")],
            [[LABELS[p], outcome(run, t), run["hundredths"] / 100] for p, run in runs],
        ),
        notes="".join(
            f"<p>{'' if single else LABELS[p] + ' · '}{t('Original entry', '原始记录')} · {run['result']}</p>"
            for p, run in runs
        ),
    )


def conditions(t):
    """What differed between the three runs. A reader needs this to judge the gap."""
    return (
        "<ul><li>"
        + t(
            "Skydive ran in the ChatGPT desktop app on the Chinese page on December 23. The app build was not disclosed.",
            "Skydive 通过 ChatGPT 桌面端运行，使用中文页面，测试日期为 12 月 23 日，应用版本号未公布。",
        )
        + "</li><li>"
        + t(
            "Freefall 0.3.0 ran with gpt-6-luna in its own headless Chrome on the Chinese page on December 23.",
            "Freefall 0.3.0 使用 gpt-6-luna，在自带的无界面 Chrome 中打开中文页面，测试日期为 12 月 23 日。",
        )
        + "</li><li>"
        + t(
            "Glide ran its December 24 build with gpt-realtime-2.1 on the English page and on a different Mac. "
            "Its limit per task was raised to 300 minutes. Six games ended as given up. An earlier build scored 42.3 points on another Mac. "
            "During development, the log of a run probably with the same seed was read.",
            "Glide 使用 12 月 24 日的版本和 gpt-realtime-2.1，在另一台 Mac 上打开英文页面。"
            "单次任务上限调高到 300 分钟，有 6 款以放弃结束。更早的版本在另一台 Mac 上得过 42.3 分。"
            "开发期间查看过一次测试的日志，那次很可能是同一局面。",
        )
        + "</li></ul><p>"
        + t(
            "Lexmount develops Glide and maintains LiveStage.",
            "Lexmount 开发 Glide，也维护 LiveStage。",
        )
        + "</p>"
    )


def sections(rows, t, digest):
    names = products(rows)
    single = len(names) == 1

    def heading(en, zh):
        return f"<h1>{t(en, zh)}</h1>"

    def link(r):
        return f'<a href="{case_link(r)}">{r["id"]}. {t(*r["names"])}</a>'

    groups = [
        (t(en, zh), [r for r in rows if r["arm"] == key]) for key, (_, en, zh) in GROUPS.items()
    ]
    figures = [
        charts.ranked_bars(
            [
                charts.Bar.rate(
                    name, sum(r["runs"][p]["passed"] for r in items), len(items), "tasks.html"
                )
                for name, items in groups
            ],
            title=("" if single else LABELS[p] + " · ") + t("Pass rate by skill", "各项能力通关率"),
            caption=t("Each game counts once", "按游戏数量统计"),
        )
        for p in names
    ]
    rate = cleared(rows, "skydive")
    score = f"{t('Game Bench points', 'Game Bench 得分')} · {points(rows):.1f}/100"
    lead = f"<h1>Skydive · {t('Games cleared', '通关率')} {rate}</h1><p>{score}</p>"
    if not single:
        lead = heading("Who clears more games in time?", "限时内谁通关更多？") + table(
            [t("Product", "产品"), t("Games cleared", "通关率"), t("Game Bench points", "Game Bench 得分")],
            [[LABELS[p], cleared(rows, p), f"{points(rows, p):.1f}/100"] for p in names],
        )
    source = f'<p><a href="{SOURCE}">Game Bench</a> · Skydive · 2026-12-23</p>'
    context = (
        "<p>"
        + t(
            "The Game Bench team ran the ChatGPT desktop app on the Chinese page with seed 1. "
            "LiveStage rescored the published details. The app build and raw recordings were not published.",
            "Game Bench 团队使用 ChatGPT 桌面端在中文页面实测，局面编号为 1。"
            "LiveStage 根据公开明细复算。原站未公布应用版本号和原始录像。",
        )
        + "</p>"
    )
    if build := rows[0]["build"]:
        source = f'<p><a href="{SOURCE}">Game Bench</a> · Skydive {build}</p>'
        context = (
            "<p>"
            + t(
                "LiveStage ran Skydive on the English page with seed 1. Each result comes from the game's final banner.",
                "LiveStage 使用英文页面实测 Skydive，局面编号为 1。每局以游戏显示的结算结果为准。",
            )
            + "</p>"
        )
    if not single:
        source = f'<p><a href="{SOURCE}">Game Bench</a> · <a href="{RESULTS}">{t("Result files", "成绩文件")}</a></p>'
        context = (
            "<p>"
            + t(
                "The Game Bench team ran each agent once with seed 1. LiveStage rescored the published details.",
                "Game Bench 团队对每款智能体各测一次，局面编号均为 1。LiveStage 根据公开明细复算。",
            )
            + "</p>"
            + conditions(t)
        )
    rules = (
        "<p>"
        + t(
            "Each game counts once. Only a clear within the time limit counts as a pass. "
            "Game Bench awards two points per clear and up to one for partial progress. "
            "The total uses the displayed progress percentages and rounds to one decimal place.",
            "每款游戏只计一次，限时内通关才算通过。原站每次通关给 2 分，未通关按进度最多给 1 分。"
            "复算使用公开的进度百分比，总分保留一位小数。",
        )
        + "</p>"
    )
    yield {
        "lead": lead,
        "core-comparison": charts.charts(*figures),
        "summary": context,
        "findings": rules,
    }
    yield dict(
        lead=heading("All games", "逐局成绩"),
        inventory=table(
            [t("Game", "游戏")]
            + [h for p in names for h in (LABELS[p], t("Points", "得分"))],
            [
                [link(r)]
                + [c for run in r["runs"].values() for c in (outcome(run, t), run["hundredths"] / 100)]
                for r in rows
            ],
        ),
    )
    yield dict(
        lead=heading("Pass rates by skill", "各项能力通关率"),
        summary=table(
            [t("Skill", "能力")]
            + ([t("Cleared", "通关数")] if single else [LABELS[p] for p in names]),
            [
                [name]
                + [f"{sum(r['runs'][p]['passed'] for r in items)}/{len(items)}" for p in names]
                for name, items in groups
            ],
        ),
        findings=f"<p>{rate} · {score}</p>" if single else "",
        notes=rules,
    )
    yield dict(
        lead=heading("Game inventory", "游戏清单"),
        definition=source,
        inventory=table(
            [t("Skill", "能力"), t("Game", "游戏")],
            [[name, link(r)] for name, items in groups for r in items],
        ),
    )
    yield dict(lead=heading("Scoring", "评分规则"), protocol=rules, notes=context)
    yield dict(
        summary=heading("Partial credit", "未通关得分")
        + table(
            [t("Game", "游戏")] + ([t("Progress", "进度")] if single else [LABELS[p] for p in names]),
            [
                [link(r)] + [outcome(run, t) for run in r["runs"].values()]
                for r in rows
                if not all(run["passed"] for run in r["runs"].values())
            ],
        ),
        notes=rules,
    )
    yield dict(
        commands=heading("Reproduce", "复算")
        + "<pre>livestage snapshot paired.json\nlivestage report paired.json report</pre>",
        notes=f'<p><a href="paired.json">JSON</a> · SHA-256 {digest}</p>',
    )
    yield dict(
        history=(
            heading("LiveStage run", "LiveStage 实测")
            if build
            else heading("Official run", "官方实测")
        )
        + source
        + context
    )
