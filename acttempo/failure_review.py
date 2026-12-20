"""Review the same paired tasks for both products, without changing their observed grades."""

from collections import Counter
from html import escape

from .paired import case_link, table

PRODUCTS = (("sky", "skydive"), ("free", "freefall"))
CONFIRMATION = {"unknown_focus", "unconfirmed"}


def flags(r, study):
    if study == "desktop":
        return any(r[p]["status"] in CONFIRMATION for _, p in PRODUCTS)
    if study == "action":
        return any(not r[p]["active"] for _, p in PRODUCTS)
    return False


def classify(r, study, code, p):
    if r[code] == 1:
        return ""
    if study == "desktop":
        return r[p]["status"]
    if study == "action":
        v = r[p]
        if not v["started"]:
            return "no_start"
        if not v["active"]:
            return "inactive"
        if v["trace"].get("left_page_ms") is not None:
            return "left_page"
        return "no_stop" if r["arm"] == "barge_in" else "no_continuation"
    if code == "free" and not r["done"]:
        return r["status"]
    return "partial" if r[code] > 0 else "graded"


def render(rows, study, t):
    matched = [r for r in rows if study != "desktop" or r["done"]]
    if not matched:
        return ""
    kept = [r for r in matched if not flags(r, study)]
    reasons = [
        Counter(filter(None, (classify(r, study, c, p) for r in matched))) for c, p in PRODUCTS
    ]
    title = t("Where trials lost credit", "未获满分的原因")
    if study == "desktop":
        note = t(
            "The remote display supplied screenshots without a native focus report or an operator to approve prompts. The second row removes a task for both agents if either session ended with unknown focus or a missing confirmation. A denial without a recorded reason stays in the sample. Freefall’s default planning budget is 600 tokens per turn. Exit codes describe how a session ended, not why every action failed.",
            "远程窗口只传递截图，没有传递原生控件焦点，也没有人批准确认请求。若任一方因焦点未知或缺少确认而停止，第二行就对双方一起剔除该题。只记录了拒绝、没有具体原因的题仍保留。Freefall 默认每轮最多生成 600 个 token。结束状态只能说明会话如何结束。",
        )
        label = t("Without unresolved confirmations", "排除未解决的确认请求")
    elif study == "action":
        note = t(
            "An interruption requires an ongoing action. The second row requires both agents to have clicked blue within 1.5 seconds before the cue and neither to have clicked red early. This conditional rate excludes failures to start. It does not replace the end-to-end result.",
            "打断的前提是操作还在继续。第二行只统计双方在提示前 1.5 秒内都点击过蓝色、且都没有提前点击红色的样本。它排除了未启动等情况，端到端结果仍包含这些样本。",
        )
        label = t("Both active at the cue", "提示时双方都在操作")
    else:
        note = t(
            "The browser issued the terminal grades. Positive rewards below one count as partial credit. A session that ended before the browser returned a grade is listed under its exit status.",
            "浏览器给出最终分数。大于 0、小于 1 的奖励记为部分得分。浏览器尚未给分就结束的任务按会话结束状态列出。",
        )

    def rates(label, group):
        return [
            label,
            *[
                f"{sum(r[c] == 1 for r in group)}/{len(group)}" if group else "—"
                for c, _ in PRODUCTS
            ],
        ]

    cols = ["Skydive", "Freefall"]
    matrix = [rates(t("All paired trials", "共同实测"), matched)]
    if study != "browser":
        matrix.append(rates(label, kept))
    out = f"<h2>{title}</h2><p>{note}</p>" + table([t("Full credit", "满分"), *cols], matrix)
    if study == "action":
        clean = [
            r
            for r in kept
            if all(
                not r[p]["trace"].get("conflicts") and "conflicts" in r[p]["trace"]
                for _, p in PRODUCTS
            )
        ]
        if clean:
            out += table(
                [t("Response conflicts", "回复冲突"), *cols],
                [
                    rates(
                        t(
                            "Both active, zero conflicts recorded on both sides",
                            "双方均在操作，且均明确记录为零冲突",
                        ),
                        clean,
                    )
                ],
            )
    ordered = sorted(set(reasons[0]) | set(reasons[1]))
    if not ordered:
        return out
    details = []
    for key in ordered:
        examples = [r for r in matched if any(classify(r, study, c, p) == key for c, p in PRODUCTS)]
        links = " · ".join(
            f'<a href="{case_link(r)}">{escape(r["id"][:12])}</a>' for r in examples[:3]
        )
        details.append([escape(key), reasons[0][key], reasons[1][key], links])
    return out + table([t("Recorded outcome", "记录状态"), *cols, t("Examples", "示例")], details)
