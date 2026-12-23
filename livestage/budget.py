"""Audit the targeted Freefall reruns against the two immutable 600-token cohorts."""

import hashlib
import json
from copy import deepcopy

BASELINES = {
    "standalone-1": "256ee439b13f4f302172397fcce932dc955a5eb4373964b626fa4dc51fe93c03",
    "macosworld-1": "67a6dc2670bf1fbc04f0c0cca0d1e5dcc003d5101f5b5d368af5b74401572f99",
}
BROWSER = "a366c4f7f917ab750a5dd204b6d192c440d1ceba3142ab055f57348bbdd6991c"
DESKTOP = "8121fae8f46b40bf226ac8752b27a70fba3e1936c343a530f2a93c50b156fe1e"


def trials(data):
    if data["edition"] == "standalone-1":
        return data["runs"]["free"]["audio"]
    return data["runs"]["freefall"]


def selected(data):
    def missed(row):
        if "result" in row:
            row = row["result"]
            return row["status"] == "output_limit" and row["raw"] != 1
        return row["status"] == "output_limit" and row["score"] != 100

    return {key: row for key, row in trials(data).items() if missed(row)}


def baseline(data):
    original = deepcopy(data)
    # The frozen cohorts predate Glide, which has no output limit to recheck.
    for part in ("runs", "profiles", "revisions"):
        original.get(part, {}).pop("glide", None)
    if "prior_600" in original:
        prior = original.pop("prior_600")
        browser = data["edition"] == "standalone-1"
        if browser:
            original["revisions"]["free"].remove(BROWSER)
        for key, before in prior.items():
            after = trials(data)[key]
            if browser:
                if (
                    after["revision"] != BROWSER
                    or before["result"]["task"] != after["result"]["task"]
                ):
                    raise ValueError("Different browser adapter or transcript")
            elif after["profile"]["code"]["remote.py"] != DESKTOP:
                raise ValueError("Different desktop adapter")
        trials(original).update(prior)
        if selected(original) != prior:
            raise ValueError("Incomplete or ineligible retry set")
    raw = json.dumps(original, sort_keys=True, allow_nan=False).encode()
    if hashlib.sha256(raw).hexdigest() != BASELINES[original["edition"]]:
        raise ValueError("Different 600-token baseline")
    return original


def combine(data, replacements):
    original = baseline(data)
    prior = selected(original)
    if replacements.keys() != prior.keys():
        raise ValueError("Expected exactly the failed, output-limited trials")
    original["prior_600"] = prior
    trials(original).update(replacements)
    if original["edition"] == "standalone-1":
        original["revisions"]["free"] = sorted(original["revisions"]["free"] + [BROWSER])
    baseline(original)
    return original


def retried(data, row):
    return row["id"] in data["prior_600"] and (
        data["edition"] == "macosworld-1" or row["arm"] == "audio"
    )


def summary(data, rows, t):
    from .paired import table

    desktop = data["edition"] == "macosworld-1"
    matched = [r for r in rows if not desktop or r["done"]]
    changed = [r for r in matched if retried(data, r)]
    n = len(changed)
    gained = sum(r["free"] == 1 for r in changed)
    limited = sum((r["freefall"] if desktop else r)["status"] == "output_limit" for r in changed)

    def scores(label, group):
        total = len(group)
        final = sum(r["free"] == 1 for r in group)
        earlier = sum(r["free"] == 1 and not retried(data, r) for r in group)
        return [
            label,
            total,
            f"{earlier} ({earlier / total:.1%})",
            f"{final} ({final / total:.1%})",
        ]

    groups = [scores(t("Overall", "全部"), matched)]
    if desktop:
        groups.append(
            scores(
                t("Office apps and Xcode", "办公应用和 Xcode"),
                [r for r in matched if r["edition"] == "workspace-1"],
            )
        )
    groups.append(scores(t("Retested", "补测样本"), changed))
    return (
        "<h2>"
        + t("Freefall at a higher output limit", "提高 Freefall 输出上限后的表现")
        + "</h2><p>"
        + t(
            f"Freefall allows 600 output tokens per planning turn by default. We reran the {n} unsuccessful trials that reached that limit, allowing 4,096 tokens per turn. {gained} earned full credit and {limited} reached the higher limit.",
            f"Freefall 默认每轮最多输出 600 个 token。将上限调至 4096 后，重新测试了触及原上限且未获满分的 {n} 道题。其中 {gained} 题获得满分，{limited} 题再次触及上限。",
        )
        + "</p>"
        + table(
            [
                t("Sample", "样本"),
                t("Trials", "题数"),
                t("Original passes", "原满分题数"),
                t("Updated passes", "现满分题数"),
            ],
            groups,
        )
        + "<p>"
        + t(
            "The updated results use the new attempt for every selected trial, including failures. All other trials are unchanged. Only previous misses were retried, so the difference also includes the effect of a second attempt.",
            "更新后的成绩采用全部补测结果，包括再次失败的题目。其他记录保持不变。由于只补测了原先未获满分的题目，分数变化也可能来自再次尝试。",
        )
        + "</p>"
    )


def review(data, rows, t):
    from html import escape
    from statistics import median

    from .paired import case_link, table

    desktop = data["edition"] == "macosworld-1"
    changes = []
    office = []
    for r in rows:
        if not retried(data, r):
            continue
        old = data["prior_600"][r["id"]]
        before, after = (old, r["freefall"]) if desktop else (old["result"], r)
        label = r["label"] if desktop else r["id"]
        counts = [
            sum(a[1] != "screen" for a in trial["actions"]) if desktop else len(trial["actions"])
            for trial in (before, after)
        ]
        if r.get("edition") == "workspace-1":
            office.append((counts, after["status"]))
        changes.append(
            [
                f'<a href="{case_link(r)}">{escape(label)}</a>',
                *counts,
                escape(after["status"]),
                t("Yes", "是") if r["free"] == 1 else t("No", "否"),
            ]
        )
    note = ""
    if office:
        before, after = [median(c[i] for c, _ in office) for i in (0, 1)]
        limited = sum(status == "output_limit" for _, status in office)
        note = (
            "<p>"
            + t(
                f"On the {len(office)} office and Xcode retries, the median number of recorded commands changed from {before:g} to {after:g}, excluding screen reads. {limited} trials still reached the output limit. A command can be a repeated click.",
                f"办公应用和 Xcode 的 {len(office)} 道补测题中，扣除读取屏幕后，每题操作次数的中位数从 {before:g} 次变为 {after:g} 次，仍有 {limited} 题触及输出上限。操作次数包含重复点击。",
            )
            + "</p>"
        )
    return (
        "<h2>"
        + t("Freefall retries by task", "Freefall 逐题补测结果")
        + "</h2>"
        + note
        + table(
            [
                t("Task", "任务"),
                t("Actions at 600", "600 时操作次数"),
                t("Actions at 4,096", "4096 时操作次数"),
                t("Final status", "结束状态"),
                t("Full credit", "满分"),
            ],
            changes,
        )
    )
