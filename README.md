# zh-natural-writing

[![Version](https://img.shields.io/badge/version-v1.3-blue.svg)](https://github.com/LAwLi3tCoding/zh-natural-writing/releases/tag/v1.3)
[![Python](https://img.shields.io/badge/python-3.9%2B%20stdlib%20only-3776AB.svg)](scripts/lint_zh.py)
[![Tests](https://img.shields.io/badge/tests-25%2F25%20passing-brightgreen.svg)](tests/)
[![Benchmark](https://img.shields.io/badge/benchmark-100%20questions%20%C3%97%2017%20domains-orange.svg)](docs/EVALUATION.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**让 GPT、Grok 等大语言模型直接写出接近 Gemini 4 Neon 水准的自然中文**——面向技术报告、设计方案（RFC / PRD / 复盘）、开源 README、商务沟通、英译中本地化与日常对话的 Agent Skill，附带 Python 3 标准库零依赖的确定性中文检查工具。

[起源故事](#为什么做这个项目) · [实测数据](#实测结果100-题基准) · [设计思路](#设计思路与工作原理) · [快速上手](#快速上手) · [CLI 工具](#确定性检查脚本零依赖) · [完整评测报告](docs/EVALUATION.md)

---

## 为什么做这个项目

从 GPT 切换到 Gemini 之后，我的第一反应是：**“啊，LLM 说人话真好啊。”**

同样写一段技术方案、研发周报、故障复盘或者把英文工程博客翻成中文，Gemini 4 Neon 写出来像一个懂行的同事顺手落笔：句子连贯、有分寸、不端着，也不会莫名其妙编数字。

但现实里我还有一批跑在 **GPT** 和 **Grok** 上的日常 bot，它们吐出来的中文依然很难直接发出去——满屏 `不是……而是……`、`全面赋能`、`当……的时候`，要么为了显干练切成一串电报短句，要么强行换上蹩脚的伪口语。

最开始我想过一个笨办法：让 GPT / Grok 写完初稿，再丢给 Antigravity 逐篇审查润色。试了几轮发现链路太长、太麻烦，每次都要二次返工，治标不治本。

后来换了个思路：**与其事后一篇篇人工或代理擦屁股，不如直接让 Antigravity + Gemini 4 Neon 蒸馏出一套可复用、可量化验证的 Agent Skill**，把“怎么写地道中文”从玄学语感拆成清晰的规则路由、两步回读和确定性检查脚本，让 GPT 和 Grok 在第一轮就能生成贴近 Neon 水准的中文文案、文档和译文。

这个仓库就是经过 **11 轮实验迭代（含 2 次防回归回滚）、100 道典型题跨模型盲评与真人盲选定标** 后沉淀下来的最终成果（`v1.3`）。

---

## 实测结果（100 题基准）

我们在 **100 道覆盖 17 个评测域的典型题目**（包含 50 题综合集、12 题开源生态集、20 题盲区留出集、18 题扩充集，其中共 **14 题英译中**）上，对 `gpt-6.2-sol`（Codex CLI）和 `grok-4.7`（Grok CLI）进行了从 **无 Skill（RAW）→ `v0.4` → `v1.3`** 的持续闭环测试，以 `Gemini 4 Neon` 原生中文作为标杆。

### 1. 无 Skill（RAW）到 `v1.3`：确定性硬指标对比（同题 `n=60`）

| 确定性指标（同题 `n=60`） | `grok-4.7` 无 Skill | `grok-4.7 + v1.3` | `gpt-6.2-sol + v1.3` | Neon 标杆 | RAW → `v1.3` 变化 |
|---|---:|---:|---:|---:|---|
| `lint_zh` 硬错 (`error`) | 5 | **0** | **0** | 0 | **清零（-100%）** |
| `lint_zh` 规则警告 (`warning`) | 9 | **5** | **4** | 8 | **-44%（优于标杆）** |
| `lint_zh` 风格问题 (`style`) | 16 | **1** | 10 | 6 | **-94%（优于标杆）** |
| 伪口语告警 / 万能 `V-得/不-X` | 3 / 7 | **0 / 3** | **0 / 1** | 0 / 2 | **清零 / -57%** |
| 句均汉字数（流水句节奏） | 19.6 字（碎句偏多） | **23.8 字** | **23.7 字** | 30.4 字 | **+21.4%** |
| 引号体例（弯 `“”` / 直角 `「」` / 混用） | 9 / **10** / 0 | **12 / 0 / 0** | 14 / 1 / 0 | 24 / 0 / 0 | **直角引号 10 → 0** |

### 2. 全量 100 题质量演进（纯 Neon 独立盲评，经 12 题真人盲选定标）

> 我们在实验中用 12 题真人完全匿名盲选对裁判可靠性做了校验：**纯 Neon 裁判与真人审美一致率达 `72.7%`**，远高于自投率 86% 的 `Sol Judge`（`54.5%`）及 50/50 均分（`45.5%`），因此最终全量结果统一采用更严格、无假阳性的纯 Neon 盲评口径。详细论证见 [docs/EVALUATION.md](docs/EVALUATION.md)。

| 全量 100 题核心指标（满分 5.0） | Neon 标杆 | `gpt-6.2-sol` (`v1.0 → v1.3`) | `grok-4.7` (`v1.0 → v1.3`) |
|---|---:|---|---|
| **纯 Neon 盲评加权均分** | **4.600** | `4.362 →` **`4.418`**（`v1.2→v1.3` `+0.114`） | `3.889 →` **`3.899`**（稳态收敛） |
| **距 Neon 主场分差**（负值 = 反超） | `0.000` | `+0.247 →` **`+0.182`**（扣主场偏移 ≈ 打平） | `+0.720 →` **`+0.701`** |
| **对 Neon 主场盲选胜率** | — | `36.0% →` **`38.0%`**（历史最高） | `11.0% →` **`15.0%`**（历史最高） |
| **事实与边界扣分均值** | `-0.025` | **`-0.005`**（百题仅 1 次轻微扣分） | `-0.055` |
| **全量硬错 / 契约通过率** | `0` / `100/100` | **`0` / `100/100`** | **`0` / `100/100`** |

- **`gpt-6.2-sol + v1.3`** 在 **开源全套件 `GH12`（`-0.102`）及 6 个评测域直接反超 Neon**（记叙散文 `4.90`、观点评论 `4.75`、润色审稿 `4.52`、伪口语回测 `4.63`、专项模式 `4.49`），在 20 题盲区留出集 `H20` 上对 Neon 胜率达 **`55%`**，并在 12 题真人盲选的 4 道英译中里以 **3:1 反超 Neon**。
- **`grok-4.7 + v1.3`** 彻底消除了硬错与伪口语，在 `H2` 人类好文防误杀（`4.51 vs 4.29`）、`H1` 长文有界改写（`4.37 vs 4.40`）和 `10_润色审稿`（`4.17 vs 4.23`）上达到与 Neon 持平或反超的水准。

完整 11 轮实验记录、全 17 域成绩、14 题英译中逐题数据与前后案例对照，请参阅 **[完整实验评测报告（docs/EVALUATION.md）](docs/EVALUATION.md)**。

---

## 设计思路与工作原理

很多“去 AI 味提示词”容易翻车，原因通常有三个：一是把去 AI 味当成**敏感词黑名单替换**，误杀正常书面语和人类好文。二是把所有体裁**一刀切压缩成碎短句**，毁掉技术方案、复盘和公告的可扫读结构。三是只写抽象口号，缺少可落地的检查机制。

`zh-natural-writing` 采用了一套工程化的四层约束架构：

```mermaid
flowchart LR
    A["输入任务 / 原稿"] --> B["第一步：先判放行<br/>达标好稿零硬改 / 逐字合同拒改"]
    B --> C["三轴路由定位<br/>任务模式 × 四大原生体裁 × 结构权限"]
    C --> D{"复杂度快慢分流"}
    D -- "常规短文 / 对话 / 邮件 / 翻译" --> E["快速直出<br/>仅加载 110 行 SKILL.md"]
    D -- "长文 bounded / 复杂 RFC / 精校" --> F["按需深查<br/>并行加载 1–2 份 references/"]
    E --> G["两步分离回读<br/>Pass 1 保真建账 · Pass 2 节奏微调"]
    F --> G
    G --> H["确定性复检（可选/长稿）<br/>lint_zh.py & eval_metrics.py"]
    H --> I["交付成稿"]
```

### 核心设计原则

1. **五级冲突裁决优先级**：事实与安全保真（含 `❌ / ✅ / ⚠️` 警示符号、数字、时间、确定度）> 用户指令与项目约定 > 机器可读内容与学科专名 > 体裁适配与流水句质感 > 国标标点与数字排版。
2. **先判放行与防误伤护栏**：面对“看看有没有 AI 味并润色一下”，先判断原稿是否已经自然扎实，达标直接放行不手痒硬改。内置 9 项经实证校验的防误伤护栏，保护合理的“首先/其次”、书面被动句、核心术语原样重复、正文设问与鲜活比喻。遇到逐字法律/合同条款要求改大白话，明确拒绝篡改正文并另附白话执行要点。
3. **四大原生体裁一等公民分流**：将 `ai-reply`、`tech-report`、`design-proposal`、`article-narrative` 拆开定义结构与扫读锚点——不把技术文档改成口水话，也不把短问答写成总-分-总小论文。同时明确事故复盘四节结构、周报去流水账、开源 README 首屏与对外公告完整体例。
4. **渐进式披露 + 零依赖确定性检查**：主控 [SKILL.md](SKILL.md) 严控在 **110 行**（远低于 220 行预算），兼顾规则覆盖率与模型单轮注意力。详细规范拆为 7 份单层 `references/` 按需读取。机械语病、杂糅、标点混用、碎短句电报体和英文假朋友交由零依赖脚本 `scripts/lint_zh.py` 确定性拦截。

---

## 快速上手

### 1. 作为 Agent Skill 安装

本仓库遵循通用的 Agent Skill 目录约定（`SKILL.md` + `references/` + `scripts/` + `assets/`）：

```bash
git clone https://github.com/LAwLi3tCoding/zh-natural-writing.git
cd zh-natural-writing

# 方式 A：链接到通用 Agent Skill 目录（Antigravity / Codex / Claude Code 等）
mkdir -p ~/.agents/skills
ln -s "$(pwd)" ~/.agents/skills/zh-natural-writing
```

### 2. 直接作为 System Prompt / Bot 规则接入（GPT / Grok / 自定义 Bot）

如果你的 bot 不支持自动发现 Skill 目录，直接把 [SKILL.md](SKILL.md)（仅 110 行）注入系统提示词即可开启快速直出路径。遇到长文有界改写、复杂 RFC / PRD 或国标精校时，按需附加对应的 `references/` 文档。

### 3. 日常触发示例

- 起草：“按 `zh-natural-writing` 写一份 Blameless 事故复盘 / 开源项目 README / 跨部门婉拒需求消息。”
- 去 AI 味改写：“把下面这段技术方案去掉 AI 味和黑话，保留全部数字和真实权衡。”
- 英译中本地化：“把这段英文工程博客 / Statuspage 通告地道地翻成中文，消除长定语翻译腔。”
- 审稿不直接改：“先标出这段稿件哪里像 AI，只列问题和建议动作，不要直接贴改写稿。”
- 阴性自检：“帮我看看这篇稿子有没有 AI 味，如果本身写得不错就直接告诉我放行。”

---

## 确定性检查脚本（零依赖）

两个脚本均仅使用 **Python 3 标准库**，无需安装任何第三方包，解析 Markdown 时自动屏蔽代码块、行内代码、数学公式、HTML、URL、路径、Frontmatter 与显式元语言举例引文，避免误报技术内容。

### 1. `scripts/lint_zh.py`：中文硬错、翻译腔与伪口语检查

```bash
# 按默认简体中文规范（zh-standard）检查单个文件或目录
python3 scripts/lint_zh.py path/to/doc.md

# 输出结构化 JSON，方便接入 CI 或供 Agent 自动修复
python3 scripts/lint_zh.py path/to/doc.md --format json

# 切换严格出版/国标档（gb-publish），或同时扫描引用块
python3 scripts/lint_zh.py path/to/doc.md --profile gb-publish --check-quotes
```

退出码约定：存在 `error` 级硬错返回 `2`，仅有 `warning` / `style` 或零告警返回 `0`。

### 2. `scripts/eval_metrics.py`：改写前后保真与质量核验

```bash
python3 scripts/eval_metrics.py original.md rewritten.md --scope bounded --format json
```

自动核对字数留存率、代码块/行内代码/URL/数字/直接引语及 `❌ / ✅ / ⚠️` 安全符号完整性，并对比翻案腔、弱动词与标点密度变化。

### 3. 运行全套单元测试

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

---

## 仓库结构

```text
zh-natural-writing/
├── SKILL.md                                 # 核心行为合同、五级优先级与三轴路由（110 行）
├── references/                              # 7 份单层按需参考规范（防注意力稀释）
│   ├── 01-fidelity-and-spans.md             # 保真宪法、安全符号保护与无源引用三模式
│   ├── 02-genre-matrix.md                   # 四大原生体裁、开源文档与受控技术中文
│   ├── 03-chinese-deai-signals.md           # 实证 AI 味信号、翻译腔 12 法与正向风格合同
│   ├── 04-grammar-collocation-norm.md       # 现代汉语语法、17 组杂糅、敬谦辞与国标标点数字
│   ├── 05-rewrite-ops-and-examples.md       # bounded/in-place 协议、审稿模板与零幻觉示例
│   ├── 06-author-voice.md                   # 作者个人文风提取（事实隔离）与【】定向校准
│   └── 07-boundary-cases.md                 # 10 类高风险防误杀边界案例库
├── assets/
│   └── whitelist.json                       # 中英混写、专名、语义符号与语境词白名单
├── scripts/
│   ├── lint_zh.py                           # Python 3 零依赖 Markdown 掩码确定性检查器
│   └── eval_metrics.py                      # 改写前后保真与硬指标对比脚本
├── docs/
│   └── EVALUATION.md                        # 全量 100 题、11 轮迭代与真人定标实验评测报告
├── tests/                                   # 25 项结构门禁与脚本单测 + 防误杀阴性对照集
└── LICENSE                                  # MIT License
```

---

## 已知边界与局限性

- **Skill 无法替代底座模型自身的中文语感上限**：在完全相同的 `v1.3` Skill 下，`gpt-6.2-sol` 可以在全量 100 题上达到 `4.418`（逼近并多域反超 Neon），而 `grok-4.7` 在硬错清零、去 AI 腔后综合分稳定收敛在 `~3.90`。对于高度依赖文学韵律、细腻临场细节与复杂常识推理的起草任务，仍建议搭配更强底座模型使用。
- **不适用于逐字法定文本或刻意仿写公文模板**：正式合同、法律条文与原始引文应原样保留，仅可另附白话说明。

---

## License

本项目采用 [MIT License](LICENSE) 开源。欢迎通过 Issue 反馈新的中文翻译腔样本、误报用例或体裁盲区。
