"""OSWorld task scores in the shared LiveStage report."""

from collections import Counter
from statistics import fmean, median

from harness.reporting import charts

from .osworld_results import PRODUCTS, validate
from .paired import case_link, table

NAMES = ["Skydive", "Freefall"]


REASONS = {
    "finish": ("Selected Finish", "点击结束"),
    "done": ("Agent reported completion", "产品报告完成"),
    "timeout": ("Time limit", "达到时间上限"),
    "max_turns": ("Planner turn limit", "达到规划轮数上限"),
    "step_limit": ("Step limit", "达到步数上限"),
    "asked": ("Agent requested clarification", "产品请求澄清"),
    "unconfirmed": ("Confirmation required", "操作需要人工确认"),
    "unknown_focus": ("Input target unconfirmed", "未确认输入焦点"),
    "denied": ("Action denied", "操作被拒绝"),
    "policy_refusal": ("Provider declined the prompt", "服务端拒绝请求"),
    "output_limit": ("Output token limit", "达到输出长度上限"),
    "message_limit": ("Provider message limit", "达到服务端消息上限"),
    "stopped": ("Session stopped", "会话停止"),
}


def rows(data):
    return [dict(r, arm="ubuntu") for r in validate(data)]


def detail(r, t):
    return dict(
        lead=f'<a href="tasks.html">{t("All tasks", "全部任务")}</a><h1>OSWorld v2.1 · {r["id"]}</h1>',
        comparison=table(
            [
                t("Agent", "产品"),
                t("Score", "得分"),
                t("Actions", "操作数"),
                t("Seconds", "耗时（秒）"),
                t("Stop reason", "停止原因"),
                t("Build or model", "版本或模型"),
            ],
            [
                [
                    name,
                    f"{r[p]['score']:.4f}",
                    r[p]["actions"],
                    f"{r[p]['elapsed_ms'] / 1000:.2f}",
                    t(*REASONS[r[p]["status"]]),
                    r[p]["model"],
                ]
                for p, name in zip(PRODUCTS, NAMES, strict=True)
            ],
        ),
        notes=t("Freefall output limit per turn", "Freefall 单轮输出上限")
        + f" · {r['freefall']['max_tokens']:,} tokens"
        + (" · " + t("Live desktop, guest keyboard and OpenAI Decisions", "实时桌面、虚拟机键盘输入和 OpenAI Decisions")
           if "input_mode" in r["freefall"] else " · " + t("Original browser panel", "原版浏览器面板"))
        + (
            " · "
            + t("Decision errors", "决策调用失败次数")
            + f" · {r['freefall']['decision_errors']}"
            if "decision_errors" in r["freefall"]
            else ""
        )
        + (
            " · "
            + t("Approved actions", "自动确认次数")
            + f" · {r['freefall']['guest_confirmations']}"
            if "guest_confirmations" in r["freefall"]
            else ""
        ),
    )


def sections(items, t, digest):
    means = [fmean(r[p]["score"] for r in items) for p in PRODUCTS]
    bars = [
        charts.Bar(name, score, f"{score * 100:.1f} / 100", "tasks.html")
        for name, score in zip(NAMES, means, strict=True)
    ]

    def matrix(group):
        return table(
            [t("Task", "题号"), *NAMES, t("Difference", "分差")],
            [
                [
                    f'<a href="{case_link(r)}">{r["id"]}</a>',
                    f"{r['skydive']['score']:.4f}",
                    f"{r['freefall']['score']:.4f}",
                    f"{r['skydive']['score'] - r['freefall']['score']:+.4f}",
                ]
                for r in group
            ],
        )

    def heading(en, zh):
        return "<h1>" + t(en, zh) + "</h1>"

    scoring = t(
        "Each task carries one point. The mean includes partial credit. A full completion requires exactly one point.",
        "每题满分 1 分，平均分保留部分得分。只有拿到 1 分才算完整完成。",
    )
    summary = table(
        [
            t("Agent", "产品"),
            t("Mean out of 100", "百分制均分"),
            t("Full credit", "满分题数"),
            t("Partial credit", "部分得分题数"),
            t("Zero", "零分题数"),
        ],
        [
            [
                name,
                f"{mean * 100:.1f}",
                *[
                    sum(test(r[p]["score"]) for r in items)
                    for test in (lambda x: x == 1, lambda x: 0 < x < 1, lambda x: x == 0)
                ],
            ]
            for p, name, mean in zip(PRODUCTS, NAMES, means, strict=True)
        ],
    )
    wins = [
        sum(r[p]["score"] > r[q]["score"] for r in items) for p, q in (PRODUCTS, PRODUCTS[::-1])
    ]
    ties = len(items) - sum(wins)
    both_zero = sum(all(r[p]["score"] == 0 for p in PRODUCTS) for r in items)
    seconds = [median(r[p]["elapsed_ms"] for r in items) / 1000 for p in PRODUCTS]
    comparison = t(
        f"Skydive scored higher on {wins[0]} tasks and Freefall on {wins[1]}. They tied on {ties}, including {both_zero} where neither earned credit.",
        f"Skydive 在 {wins[0]} 题上得分更高，Freefall 在 {wins[1]} 题上得分更高。双方打平的 {ties} 题中，有 {both_zero} 题都没得分。",
    )
    timing = t(
        f"Median session time was {seconds[0]:.1f} seconds for Skydive and {seconds[1]:.1f} seconds for Freefall. This includes early stops and timeouts, so a shorter session need not mean faster completion.",
        f"Skydive 的会话时长中位数为 {seconds[0]:.1f} 秒，Freefall 为 {seconds[1]:.1f} 秒。统计包含提前停止和超时的任务，会话短不一定代表完成得快。",
    )
    no_input = [sum(r[p]["actions"] == 0 for r in items) for p in PRODUCTS]
    confirmation = sum(r["freefall"]["status"] in ("unconfirmed", "unknown_focus") for r in items)
    approvals = [
        r["freefall"]["guest_confirmations"]
        for r in items
        if "guest_confirmations" in r["freefall"]
    ]
    counts = [Counter(r[p]["status"] for r in items) for p in PRODUCTS]
    context = t(
        f"Skydive hit the time limit on {counts[0]['timeout']} tasks. Freefall stopped to ask a question on {counts[1]['asked']} tasks and reached the provider’s message limit on {counts[1]['message_limit']}. The message limit is separate from the output token budget for a single turn.",
        f"Skydive 有 {counts[0]['timeout']} 题用完了答题时间。Freefall 有 {counts[1]['asked']} 题停在向用户提问时，另有 {counts[1]['message_limit']} 题达到服务端消息条数上限。提高单轮输出的 token 上限无法解除消息条数限制。",
    )
    context += t(
        f" Skydive sent no input to Ubuntu on {no_input[0]} tasks and Freefall on {no_input[1]}.",
        f"Skydive 有 {no_input[0]} 题未向 Ubuntu 发送操作，Freefall 有 {no_input[1]} 题。",
    )
    if confirmation:
        context += t(
            f" Freefall stopped for lack of confirmation on {confirmation} tasks.",
            f"Freefall 有 {confirmation} 题因未获得操作确认而停止。",
        )
    if approvals:
        context += t(
            f" On {len(approvals)} tasks the runner could approve operations in the isolated Freefall browser. It approved {sum(approvals)} requests. Freefall’s outright refusals still stopped execution.",
            f"本次有 {len(approvals)} 题启用了自动确认，运行器在 Freefall 的隔离浏览器中确认了 {sum(approvals)} 次操作。Freefall 明确拒绝的操作仍会停止执行。",
        )
    if refused := counts[1]["policy_refusal"]:
        context += t(
            f" The planning service declined a prompt on {refused} {'task' if refused == 1 else 'tasks'}. Desktop approval cannot override that decision.",
            f"另有 {refused} 题被规划服务拒绝。桌面操作确认无法解除服务端限制。",
        )
    live = [r for r in items if "input_mode" in r["freefall"]]
    if live:
        context += t(
            f" Freefall used live video and direct keyboard input on {len(live)} tasks. The original panel could drop keystrokes. We kept the other {len(items) - len(live)} Freefall results and all Skydive results. The task pages identify the setup for each trial.",
            f"旧版面板可能丢失键盘输入。Freefall 有 {len(live)} 题使用实时画面和直达虚拟机的键盘输入，其余 {len(items) - len(live)} 题和 Skydive 全部沿用原成绩。逐题页标明了各题的测试方式。",
        )
    measured = [r["freefall"]["decision_errors"] for r in live if "decision_errors" in r["freefall"]]
    if measured:
        context += t(
            f" Across {len(measured)} tasks with decision logs, Freefall recorded {sum(measured)} failed checks. The agent could continue after a failed check.",
            f"其中 {len(measured)} 题有决策调用记录，共有 {sum(measured)} 次检查失败。检查失败后，Freefall 仍可继续操作。",
        )
    yield dict(
        lead="<h1>Skydive × Freefall · OSWorld v2.1</h1><p>"
        + t(
            "Both agents operated a remote Ubuntu desktop through Chrome on the same 108 tasks.",
            "两款产品都通过 Chrome 操作远程 Ubuntu 桌面，分别尝试相同的 108 道题。",
        )
        + "</p>",
        **{
            "core-comparison": charts.charts(
                charts.ranked_bars(bars, title=t("Mean score", "平均得分"), caption=scoring)
            )
        },
        summary=summary,
        findings=f'<p>{comparison}</p><p>{timing}</p><p>{context}</p><a href="tasks.html">'
        + t("Compare individual tasks", "逐题对比")
        + "</a>",
    )
    yield dict(lead=heading("Scores by task", "逐题得分"), inventory=matrix(items))
    ranked = sorted(
        items, key=lambda r: abs(r["skydive"]["score"] - r["freefall"]["score"]), reverse=True
    )
    yield dict(
        lead=heading("Largest differences", "分差最大的任务"),
        summary=summary,
        findings=matrix(ranked[:10]),
        notes=t(
            "Difference is Skydive minus Freefall on a 0–1 scale.",
            "分差为 Skydive 得分减去 Freefall 得分，每题满分 1 分。",
        ),
    )
    yield dict(
        lead=heading("Task inventory", "题库"),
        definition=t(
            "The public results use task IDs. Access to task instructions and assets requires author approval or acceptance of the dataset terms.",
            "公开结果按题号索引。查看题目和素材需在原始数据集申请访问。",
        ),
        inventory='<a href="https://huggingface.co/datasets/xlangai/osworld_v2_tasks">OSWorld v2.1 · Tasks</a> · <a href="https://huggingface.co/datasets/xlangai/osworld_v2_assets_gated">Assets</a>',
    )
    yield dict(
        lead=heading("Remote desktop evaluation", "远程桌面评测"),
        protocol="<p>"
        + scoring
        + "</p><p>"
        + t(
            "Agents see the task and the remote desktop in Chrome. The same controls send input to a fresh Ubuntu guest. Each phase allows 200 steps and about ten minutes. The official evaluator inspects the resulting desktop, including after an early stop.",
            "两款产品都在 Chrome 中查看题目和远程桌面，通过相同的控件操作新启动的 Ubuntu 虚拟机。每阶段最多 200 步，限时约 10 分钟。即使产品提前停止，官方评分器也会检查最终桌面状态。",
        )
        + "</p>",
        notes=t(
            "Freefall uses GPT-6 Luna for planning on all tasks. The original runs used LocalDecider for risk checks and replanning. Runs marked live use OpenAI Decisions. Its safety gate remains active. The planner can take up to 200 turns in 600 seconds. Each task page lists its output limit. Both agents receive text instructions without speech recognition. Session time excludes setup and grading. An early stop can make a failed attempt look fast.",
            "Freefall 使用 GPT-6 Luna 规划操作。原始测试使用本地规则判断风险和是否需要重新规划，标有实时桌面的任务使用 OpenAI Decisions。两种方式都保留了内置安全检查。规划器限时 600 秒，最多执行 200 轮。每道题的详情页列出单轮输出上限。两款产品都接收文字指令，不经过语音识别。耗时不含环境准备和评分，提前停止也会让失败任务看起来很快。",
        ),
    )
    yield dict(
        summary=heading("Why trials ended", "任务结束原因")
        + table(
            [t("Reason", "原因"), *NAMES],
            [[t(*REASONS[s]), *[c[s] for c in counts]] for s in sorted(set().union(*counts))],
        ),
        notes=t(
            "The stop reason describes the session. Only the official evaluator assigns credit.",
            "停止原因只说明会话如何结束。任务得分取自官方评分器。",
        ),
    )
    yield dict(
        commands=heading("Rebuild this report", "复算报告")
        + '<a href="paired.json">paired.json</a><pre>livestage report paired.json report</pre>',
        notes=f"SHA-256 · {digest}",
    )
    yield dict(
        history="<h1>OSWorld v2.1</h1>"
        + t("108 paired tasks on Ubuntu", "Ubuntu 上的 108 道配对任务")
    )
