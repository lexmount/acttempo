<div align="center">

<img src="assets/overview.png" alt="LiveStage：听到“嗯”继续操作，听到“等一下”就换动作" width="640">

[English](../README.md) · **简体中文**

[![CI](https://github.com/lexmount/livestage/actions/workflows/check.yml/badge.svg)](https://github.com/lexmount/livestage/actions/workflows/check.yml)
[![PyPI](https://img.shields.io/pypi/v/livestage?color=356a91)](https://pypi.org/project/livestage/)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-356a91)](../pyproject.toml)
[![License: Apache 2.0](https://img.shields.io/badge/code-Apache--2.0-51735b)](../LICENSE)
[![Leaderboard](https://img.shields.io/badge/Leaderboard-livestage.lexmount.io-51735b)](https://livestage.lexmount.io/)

[评测结果](#评测结果) · [快速开始](#快速开始) · [评测方向](#评测方向) · [评测原则](#评测原则) · [实机评测](#实机评测) · [提交成绩](#提交成绩) · [参与贡献](../CONTRIBUTING.md)

</div>

**LiveStage 是一个开源框架，用于评测实时电脑操作智能体。**

评测涵盖桌面和浏览器任务、限时游戏以及全双工语音交互。智能体能完成任务吗？你中途插话时，它能分清什么时候该停、什么时候该继续吗？

下面是 OpenAI 的 Skydive 和开源智能体 Freefall 听到同一句插话时的反应。

![Skydive 与 Freefall 并排操作。两边先一直点蓝键，用户插话后，Skydive 改点红键，Freefall 还在点蓝键。](assets/interruption.gif)

*要求是一直点蓝键，听到插话就改点红键。橙色圆圈是点击位置。这是按真实速度录制的示范，不计入成绩。*

## 评测结果

[![Skydive 和 Freefall 的六项成绩对比。Skydive 在六项中均领先，游戏和 Mac 应用任务的差距最大。](assets/results.svg)](https://livestage.lexmount.io/zh#overview-title)

截至 2026 年 12 月 25 日，Skydive 和 Freefall 有六项可比成绩。Glide 参加了其中四项，成绩见下表。[查看完整榜单、评测报告和逐题记录](https://livestage.lexmount.io/zh#overview-title)

| 方向 | 题库 | 每款产品的用例数 | Skydive | Freefall | Glide |
| --- | --- | ---: | ---: | ---: | ---: |
| 用电脑 | macOSWorld，真实 Mac 应用 | 217 | **74.7%** | 12.0% | – |
| 用电脑 | MiniWoB++，网页小任务 | 260 | **86.9%** | 63.1% | 80.8% |
| 用电脑 | OSWorld v2.1，Ubuntu 长任务 | 108 | **10.7 / 100** | 1.2 / 100 | – |
| 玩游戏 | Game Bench，限时网页游戏 | 50 | **72.0%** | 6.0% | 28.0% |
| 插话 | Full-Duplex-Bench，操作 | 498 | **95.4%** | 75.3% | 84.7% |
| 插话 | Cekura，操作 | 84 | 88.1% | 67.9% | **94.0%** |
| 插话 | Full-Duplex-Bench，停止说话 | 400 | 未检测到语音 | 62.0% | – |

OSWorld 是平均得分，做到一部分也有分。其余都是通过率。“–”表示还没有公开成绩。

比较产品前，请留意：

- 成绩只代表各份报告里写明的版本和设置。Freefall 测的是核心程序，搭配指定的 OpenAI 模型，没有走完整的 Mac 客户端。
- 除 Game Bench 外，题目和录音都是英文。每道题在每种输入方式下只计一次成绩，差距很小时，换一次测试结果可能不同。
- Game Bench 的成绩来自该题库的官方测试。Skydive 和 Freefall 用的是中文页面，Glide 用的是英文页面。Glide 的旧版本得过 42.3 分，现在是 37.2 分。
- LiveStage 由揽岳智能（Lexmount）维护，Glide 也是我们开发的。Glide 此前用其他随机种子练习过 MiniWoB++ 的题目。它的旧版本也跑过同一批 Cekura 和 Full-Duplex-Bench 事件，前者 84 个里先后通过 44 个和 49 个，后者 498 个里先后通过 351 个和 268 个，开发时分析过失败的事件。

想看完整分析，请读[《Freefall vs Skydive》](https://yours.lexmount.cn/artifact-site/s/akkNHIVdQZv_)。

## 面向 Agent 的入口

把下面的提示词发给你的编程智能体。

核对公开成绩：

```text
请按照 https://github.com/lexmount/livestage#reproduce-the-published-comparison 的说明，用公开的测试记录重新计算 Skydive 和 Freefall 的成绩，生成中文报告，并告诉我结果是否和榜单一致。
```

评测其他产品：

```text
请安装并使用 https://github.com/lexmount/livestage/blob/main/.agents/skills/livestage/SKILL.md 里的 LiveStage 评测 Skill，帮我评测［想比较的产品］。
```

## 快速开始

使用 Python 3.11 或更新版本，从 [PyPI](https://pypi.org/project/livestage/) 安装 LiveStage，再用公开的测试记录生成一份报告：

```sh
pip install livestage
curl -fLO https://raw.githubusercontent.com/lexmount/livestage-site/main/results/fdb-action.json
livestage report fdb-action.json report
```

打开 `report/zh/index.html`。报告包含全部 498 个插话用例，每个用例都有单独的页面，能看到智能体什么时候点了什么。整个过程不需要账号、API 密钥，也不会操作你的桌面。

`livestage snapshot fdb-action.json` 会以 JSON 格式输出榜单数据，`livestage --help` 列出其他命令。

### 复现公开成绩

下面的命令会重新计算全部七项公开成绩，并生成对应的报告。需要 Git、Python 3.13 和 [uv](https://docs.astral.sh/uv/)。

```sh
git clone https://github.com/lexmount/livestage.git
git clone https://github.com/lexmount/livestage-site.git
cd livestage
uv venv --python 3.13 .venv/controller
uv pip install --python .venv/controller/bin/python -r workflow.txt .
.venv/controller/bin/python -I scripts/reproduce.py ../livestage-site ../reports
```

汇总数据在 `../reports/summary.json`，各项中文报告在 `../reports/<study>/zh/index.html`。这一步核对的是已有记录的判分。想知道产品现在的表现，需要重新做[实机评测](#实机评测)。[更多复现说明](reproduce.md)

## 评测方向

| 方向 | 考什么 | 题库 | 运行指南 |
| --- | --- | --- | --- |
| 用电脑 | 事情能不能做完？ | [macOSWorld](https://github.com/showlab/macosworld)、[MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus)、[OSWorld v2.1](https://github.com/xlang-ai/OSWorld-V2) | [Mac](../scripts/desktop/README.md) · [网页](running.md#run-a-paired-browser-evaluation) · [Ubuntu](osworld.md) |
| 玩游戏 | 画面一直在变，跟不跟得上？ | [Game Bench](https://yours.lexmount.com/artifact-site/s/ALJn_HAWlm4P) | [指南](running.md#run-game-bench) |
| 插话 | 听到“等一下”会停，听到“嗯”会继续吗？ | [Full-Duplex-Bench](https://github.com/DanielLin94144/Full-Duplex-Bench)、[Cekura](https://huggingface.co/datasets/cekura/turn-taking-bench) | [Full-Duplex-Bench](running.md#full-duplex-bench-caller-events) · [Cekura](running.md#action-interruption) |

插话测试把原题库的录音改成了点按钮的任务，成绩不能和原题库自己的榜单比较。各方向的判分方法和选题过程见 [TRACKS.md](../TRACKS.md)。

## 评测原则

```mermaid
flowchart LR
    A["相同的题目<br/>和录音"]:::input --> B["各产品通过<br/>适配器运行"]:::run
    B --> C["保存点击、声音<br/>和最终状态"]:::evidence
    C --> D["按结果<br/>判分"]:::score
    D --> E["报告<br/>可逐题查看"]:::evidence
    classDef input fill:#eff6ff,stroke:#60a5fa,color:#1e3a8a
    classDef run fill:#f5f3ff,stroke:#a78bfa,color:#4c1d95
    classDef evidence fill:#f0fdf4,stroke:#4ade80,color:#14532d
    classDef score fill:#fffbeb,stroke:#fbbf24,color:#78350f
```

1. **考同一套题。** 对比的产品使用相同的题目、录音和时限。有些差别没法抹平，比如各产品操作桌面的方式不同，报告里会写明。
2. **看实际结果。** 按网页或应用的最终状态、点击记录和录到的声音判分。智能体说“做完了”不算分。OSWorld 有部分题目使用该题库自带的模型判分。
3. **保留失败。** 测完但没做对的题，照样计入总数。评测中断后只补测缺少的题。如果因为设置问题需要重跑，报告会标明替换了哪些用例。
4. **一次只量一件事。** 听懂、停手和停止说话是三项不同的成绩。没有测到的，就写明没有测到。

## 实机评测

实机评测会操作真实产品，可能控制键盘和鼠标、录制屏幕，并产生 API 费用。请使用专门的 Mac 或 macOS 虚拟机，里面不要放个人文件。

机器准备、题目下载和各题库的运行命令见[实机评测指南](running.md)（英文）。OSWorld v2.1 还需要一台 [Ubuntu 主机](osworld.md)。

### 接入你的智能体

目前接入新产品需要写代码。你要实现一个驱动，负责发送文字或语音任务、停止产品并记录版本。可以参考 [browser_live.py](../livestage/browser_live.py) 里的 Glide 驱动，[worker.py](../livestage/worker.py) 展示了驱动如何启动。现有的对比报告是围绕 Skydive 和 Freefall 设计的，动手前请先[提一个 issue](https://github.com/lexmount/livestage/issues/new/choose)，一起确定成绩怎么展示。

## 提交成绩

请把成绩和证据提交到[网站仓库](https://github.com/lexmount/livestage-site#for-agents)，并注明产品的准确版本和所用题目。录像、操作记录和密钥不要放进本仓库。

## 数据与许可

LiveStage 的代码采用 [Apache 2.0](../LICENSE) 许可。上游题目和录音沿用各自的条款，其中 [macOSWorld 仅限非商业用途](https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/LICENSE)，OSWorld v2.1 的题目需要向作者申请。详见[第三方声明](../NOTICE)。

| 仓库 | 内容 |
| --- | --- |
| [livestage](https://github.com/lexmount/livestage) | 运行器、产品适配器、判分和报告生成 |
| [livestage-site](https://github.com/lexmount/livestage-site) | 榜单和公开的测试记录 |
| [Webstone](https://github.com/lexmount/webstone) | 姊妹项目，评测浏览器和网页工具。LiveStage 使用了它的调度器和报告模板 |

## 参与贡献

欢迎报告问题、指出判错的题、接入新产品，或者带来更难的题。请先看[贡献指南](../CONTRIBUTING.md)，或直接[提 issue](https://github.com/lexmount/livestage/issues/new/choose)。

[开发指南](development.md) · [更新日志](../CHANGELOG.md) · [安全](../SECURITY.md)

## 引用

引用本软件请使用 [CITATION.cff](../CITATION.cff) 或 [BibTeX 条目](../README.md#cite-livestage)。引用某项成绩时，请附上报告链接和日期，并引用所用的原始题库。
