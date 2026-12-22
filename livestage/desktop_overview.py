"""One macOSWorld inventory, with a distinct denominator for paired results."""

import hashlib
import json
from collections import Counter
from html import escape
from pathlib import Path
from textwrap import shorten

from harness.reporting import charts

from .budget import BASELINES
from .desktop_report import PRODUCTS, SOURCE, copy_for, skydive_builds, suite_info, verified_record
from .desktop_report import detail as suite_detail
from .paired import case_link, table, task_view

EDITION = "macosworld-1"
TASKS_SHA = "88e71cfc475df96bd6a5a934a0202f0e0c81b1dfb465dfee580080864c0d1f08"
FAMILIES = {
    "sys_apps": ("Apps", "系统应用"),
    "sys_and_interface": ("System", "系统与界面"),
    "file_management": ("Files", "文件管理"),
    "productivity": ("Productivity", "办公"),
    "multi_apps": ("Multiple apps", "跨应用"),
    "media": ("Media", "媒体"),
    "safety": ("Safety", "安全"),
    "advanced": ("Advanced", "高级"),
}


def collect(checkout, root, inventories):
    tasks = {
        str(p.relative_to(checkout)): p.read_bytes().decode()
        for p in (checkout / "tasks").glob("*/*.json")
    }
    suites = {p.stem: p.read_text() for p in inventories.glob("*.tsv")}
    runs = {p: {} for p in PRODUCTS}
    for suite, inventory in suites.items():
        for line in inventory.splitlines():
            key = Path(line.split()[0]).stem
            for product, results in runs.items():
                path = root / suite / product / (key + ".json")
                if path.is_file():
                    results[key] = json.loads(path.read_bytes())
    return dict(edition=EDITION, tasks=tasks, inventories=suites, runs=runs)


def rows(data):
    if "prior_600" in data:
        from .budget import baseline

        baseline(data)
    h = hashlib.sha256()
    tasks = {}
    for path, raw in sorted(data["tasks"].items()):
        digest = hashlib.sha256(raw.encode()).hexdigest()
        h.update(f"{path} {digest}\n".encode())
        task = json.loads(raw)
        key = task["id"]
        if key != Path(path).stem or key in tasks:
            raise ValueError("Invalid task ID")
        tasks[key] = dict(
            id=key,
            key=key,
            arm=Path(path).parent.name,
            url=SOURCE + path,
            task=task,
            digest=digest,
            edition="",
            label=shorten(task["task"]["en"], width=84, placeholder="…"),
            sky=None,
            free=None,
        )
    if h.hexdigest() != TASKS_SHA:
        raise ValueError("Expected the complete e2ca833 macOSWorld checkout")
    runs = data["runs"]
    if set(runs) != set(PRODUCTS):
        raise ValueError("Expected both product inventories")
    for suite, inventory in data["inventories"].items():
        edition = suite + "-1"
        labels, profiles, expected = suite_info(edition)
        if hashlib.sha256(inventory.encode()).hexdigest() != expected:
            raise ValueError("Different desktop inventory")
        for label, line in zip(labels, inventory.splitlines(), strict=True):
            path, digest = line.split()
            key = Path(path).stem
            r = tasks[key]
            if r["edition"] or r["digest"] != digest or r["url"] != SOURCE + path:
                raise ValueError("Conflicting inventory")
            r.update(edition=edition, label=r["label"] if label == key else label)
            for p, code in zip(PRODUCTS, ("sky", "free"), strict=True):
                if key in runs[p]:
                    r[p] = verified_record(runs[p][key], p, key, digest, profiles, edition)
                    r[code] = r[p]["score"] // 100
    for p in PRODUCTS:
        if set(runs[p]) != {k for k, r in tasks.items() if p in r}:
            raise ValueError("Unregistered task record")
    for r in tasks.values():
        r["done"] = all(p in r for p in PRODUCTS)
    return list(tasks.values())


def flat(r):
    d = r["task"]
    row = dict(
        task_id=r["key"],
        family=r["arm"],
        snapshot=d["snapshot"]["en"],
        force_ec2=bool(d.get("force_ec2")),
        study=r["edition"].removesuffix("-1"),
    )
    for field in (
        "skydive",
        "skydive_score",
        "freefall",
        "freefall_score",
        "skydive_dialog",
        "freefall_dialog",
        "freefall_files_panel",
        "skydive_upstream_score",
        "freefall_upstream_score",
        "skydive_files_panel",
    ):
        p, _, name = field.partition("_")
        row[field] = r.get(p, {}).get(name or "status", "")
    row["coverage"] = (
        "paired" if r["done"] else next(("only " + p for p in PRODUCTS if p in r), "unmeasured")
    )
    return dict(row, source=r["url"], task_sha256=r["digest"])


def require_paired(records):
    paired = sum(all(r[p + "_score"] != "" for p in PRODUCTS) for r in records)
    if not records or paired != len(records):
        raise ValueError(
            f"Only {paired}/{len(records)} tasks have verified scores for both products"
        )


def link(r):
    return f'<a href="{case_link(r)}">{escape(r["label"])}</a>'


def score(r, p):
    return "—" if p not in r else str(r[p]["score"] // 100)


def detail(r, t):
    prompt = escape(r["task"]["task"]["en"])
    if any(p in r for p in PRODUCTS):
        page = suite_detail({**r, "id": escape(r["label"])}, t)
        if not r["done"]:
            page["lead"] = page["lead"].replace("tasks.html", "data.html#" + r["arm"])
    else:
        page = dict(
            lead=f'<a href="data.html#{r["arm"]}">{t("All tasks", "全部任务")}</a><h1>{escape(r["label"])}</h1><a href="{r["url"]}">{r["key"]}</a>',
            comparison=t("Neither product has a verified result.", "两款产品均缺测。"),
            notes="",
        )
    page["lead"] += "<p>" + prompt + "</p>"
    if r["edition"]:
        page["notes"] = "<p>" + copy_for(r["edition"], t)[3] + "</p>" + page["notes"]
    return page


def sections(items, t, digest):
    shared = [r for r in items if r["done"]]
    n, total = len(shared), len(items)
    sky, free = (sum(r[k] for r in shared) for k in ("sky", "free"))
    both = sum(r["sky"] * r["free"] for r in shared)
    categories = [
        (k, t(*names)) for k, names in FAMILIES.items() if any(r["arm"] == k for r in items)
    ]
    partial = n < total
    header = t("Paired coverage", "共同实测")

    def matrix(group):
        return table(
            [t("Task", "任务"), *PRODUCTS.values()],
            [[link(r), *[score(r, p) for p in PRODUCTS]] for r in group],
        )

    def counts(group):
        return [
            len(group),
            *[sum(p in r for r in group) for p in PRODUCTS],
            sum(r["done"] for r in group),
        ]

    overview = table(
        [t("Category", "类别"), t("Tasks", "题数"), *PRODUCTS.values(), header],
        [
            [
                f'<a href="data.html#{key}">{name}</a>',
                *counts([r for r in items if r["arm"] == key]),
            ]
            for key, name in categories
        ]
        + [[t("Total", "总计"), *counts(items)]],
    )
    bars = [
        charts.Bar.rate(name, sum(p in r for r in items), total, "data.html")
        for p, name in PRODUCTS.items()
    ]
    caption = t("Tasks with a verified result", "已有有效结果的题目")
    if n:
        bars = [
            charts.Bar.rate(name, value, n, "tasks.html")
            for value, name in zip([sky, free], PRODUCTS.values(), strict=True)
        ]
        caption = t("Full credit on shared tasks", "共同实测题中的满分率")
    summary = (
        t(
            f"On the same {n} tasks, Skydive passed {sky}/{n} and Freefall passed {free}/{n}. Both passed {both}.",
            f"在共同实测的 {n} 题中，Skydive 通过 {sky}/{n}，Freefall 通过 {free}/{n}，其中 {both} 题双方均通过。",
        )
        if n
        else t(
            "No task has two verified results yet.", "目前没有任何一题同时具备两款产品的有效成绩。"
        )
    )
    caveat = (
        t(
            "The shared tasks cover only part of macOSWorld. The counts below show coverage in each category. A missing result never counts as a failed task.",
            "共同实测的题目只覆盖部分 macOSWorld 任务。下表列出各类任务的实测数量，缺测不计为失败。",
        )
        if partial
        else t(
            "Both products have a verified result for every task.", "每道题都有两款产品的有效结果。"
        )
    )
    if shared and all(r["edition"] == "navigation-1" for r in shared):
        caveat = t(
            "All paired trials involved navigating apps or settings. These results cannot predict performance on the full suite.",
            "共同实测的题目都要求打开应用或找到设置项，结果仅反映这类操作的表现。",
        )
    if partial:
        single = sum(sum(p in r for p in PRODUCTS) == 1 for r in items)
        missing = total - n - single
        if single:
            caveat += t(
                f" Only one product ran on {single} tasks. Neither has a verified result on {missing}.",
                f"另有 {single} 题只有一款产品的有效记录，{missing} 题双方均缺测。",
            )
        elif missing and all(r["task"].get("force_ec2") for r in items if not r["done"]):
            caveat = t(
                f"macOSWorld assigns the remaining {missing} tasks to EC2 Mac instances. They cover iMovie and Maps and are excluded from both pass rates.",
                f"macOSWorld 指定其余 {missing} 题在 EC2 Mac 上执行，涉及 iMovie 和地图。这些题不计入双方的通过率。",
            )
    yield dict(
        lead=f"<h1>Skydive × Freefall · macOSWorld</h1><p>{header} {n}/{total}</p><p>{summary}</p>",
        **{
            "core-comparison": charts.charts(
                charts.ranked_bars(
                    bars, title=caption, caption=f"{n if n else total} " + t("tasks", "题")
                )
            )
        },
        summary=f"<p>{caveat}</p>",
        findings=overview,
    )
    yield dict(
        lead=f'<h1>{t("Same-task comparison", "同题比较")}</h1><p><a href="data.html">{t("All tasks, including missing results", "查看全部任务及缺测情况")}</a></p>',
        inventory=task_view(shared, t, modes=categories) if n else f"<p>{summary}</p>",
    )
    yield dict(
        lead=f"<h1>{t('Where the outcomes differed', '两款产品在哪些题上表现不同')}</h1>",
        summary=table(
            [t("Outcome", "结果"), t("Tasks", "题数")],
            [
                [t("Skydive only", "仅 Skydive 通过"), sky - both],
                [t("Freefall only", "仅 Freefall 通过"), free - both],
                [t("Both passed", "双方均通过"), both],
                [t("Neither passed", "双方均未通过"), n - sky - free + both],
            ],
        ),
        findings=matrix([r for r in shared if r["sky"] != r["free"]]),
        notes=f"<p>{caveat}</p>",
    )
    yield dict(
        lead=f"<h1>{t('Task inventory', '全部任务')}</h1>",
        definition="<p>"
        + t(
            "1 = full credit, 0 = no full credit, — = no verified result. Select a task to inspect its prompt and recorded actions.",
            "1 表示满分，0 表示未得满分，— 表示缺测。点击任务查看原题、评分依据和操作记录。",
        )
        + "</p>",
        inventory="".join(
            f'<h2 id="{key}">{name}</h2>' + matrix([r for r in items if r["arm"] == key])
            for key, name in categories
        ),
    )
    budget_note = ""
    if digest == BASELINES[EDITION]:
        budget_note = t(
            " Freefall used its default limit of 600 output tokens per planning turn.",
            "Freefall 每轮规划采用默认的 600 个输出 token 上限。",
        )
    builds = skydive_builds(items)
    suites = sorted({r["edition"] for r in items if r["edition"]})
    yield dict(
        lead=f"<h1>{t('How tasks were scored', '评分方法')}</h1>",
        protocol="<p>"
        + t(
            f"The English tasks come from macOSWorld revision e2ca833. Skydive build {builds} and Freefall 9f629e4 with gpt-6-luna used a Chrome control panel connected to a 1024 × 768 Mac desktop. Each trial allowed up to 105 seconds of interaction. Freefall had 100 seconds to plan, with up to 25 turns.",
            f"采用 macOSWorld e2ca833 版英文任务。Skydive {builds} 与 Freefall 9f629e4（gpt-6-luna）通过 Chrome 面板操作 1024 × 768 的 Mac 桌面。每次交互最长 105 秒，Freefall 最多规划 100 秒、执行 25 轮。",
        )
        + budget_note
        + "</p>",
        notes=table(
            [t("Study", "任务组"), t("Scoring and setup", "评分与环境")],
            [[copy_for(e, t)[0], copy_for(e, t)[3]] for e in suites],
        ),
    )
    statuses = {p: Counter(r[p]["status"] for r in items if p in r) for p in PRODUCTS}
    capped = [r for r in shared if r["freefall"]["status"] == "output_limit"]
    cap_note = ""
    if capped:
        passed = sum(r["free"] for r in capped)
        cap_note = t(
            f"Freefall reached its per-turn output limit on {len(capped)} shared tasks. The Mac showed a completed task in {passed} of those runs. This limit applies to a model response, independent of the account's remaining quota.",
            f"Freefall 在 {len(capped)} 道共同实测题中达到单轮输出上限，其中 {passed} 题的桌面最终状态仍满足要求。该限制针对单次模型回复，与账号剩余额度无关。",
        )
    counts_by_status = table(
        [t("Exit status", "结束状态"), *PRODUCTS.values()],
        [[s, *[c[s] for c in statuses.values()]] for s in sorted(set().union(*statuses.values()))],
    )
    adjustments = [
        [link(r), name, r[p]["upstream_score"], r[p]["score"]]
        for r in items
        for p, name in PRODUCTS.items()
        if p in r and r[p].get("upstream_score", r[p]["score"]) != r[p]["score"]
    ]
    yield dict(
        summary=f"<h1>{t('All recorded trials', '全部实测记录')}</h1>"
        + counts_by_status
        + (f"<p>{cap_note}</p>" if cap_note else ""),
        notes="<p>"
        + t(
            "Exit status describes how a run ended. The task score comes from the guest state. The table lists cases where a local check changed the original score.",
            "结束状态说明一次运行如何终止，得分取决于虚拟机的最终状态。下表列出本地校验改变原始得分的题目。",
        )
        + "</p>"
        + table(
            [
                t("Task", "任务"),
                t("Product", "产品"),
                t("Original", "原评分"),
                t("Adjusted", "校验后"),
            ],
            adjustments,
        ),
    )
    yield dict(
        commands=f'<h1>{t("Rebuild the report", "复算报告")}</h1><a href="paired.json">paired.json</a><p>SHA-256 · {digest}</p><pre>python -m livestage.paired paired.json report</pre>',
        notes="<p>"
        + t(
            "This command verifies saved trials and rebuilds the report offline. It does not run either product.",
            "该命令离线校验已保存的记录并重新生成报告，不会启动参赛产品。",
        )
        + '</p><a href="https://github.com/lexmount/livestage/tree/main/scripts/desktop">LiveStage</a>',
    )
    yield dict(history=f"<h1>macOSWorld · e2ca833</h1><p>{header} {n}/{total}</p>")
