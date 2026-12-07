# zh-natural-writing

面向中文文章、技术报告、设计方案（RFC/PRD/复盘）与 AI 纯文字回复的去 AI 味、去翻译腔与规范写作 Agent Skill。

## 设计原则

1. **事实与安全优先**：任何改写不得新增事实、编造数字、篡改直接引语、漂移确定程度（如把“可能”改成“必然”），或误删 `❌ / ✅ / ⚠️` 等语义警示符号。
2. **实证驱动而非拍脑袋禁词**：吸收现代汉语本体规律（话题—说明、意合流水句、双音节 2+1 音步）与大规模配对语料实测结果，精准清理翻案腔、同义词轮换、长前置定语、结论提示冒号和弱动词，同时设 9 项防误伤护栏，保护正常被动句、核心术语重复、句内排比、正文问句与鲜活比喻。
3. **四体裁原生分流**：将 `ai-reply`、`tech-report`、`design-proposal`、`article-narrative` 作为一等公民分别定义逻辑结构与去味红线，不把技术文档改成口水话，也不把短对话写成总-分-总小论文。
4. **渐进式披露 + 零依赖确定性检查**：主控 [SKILL.md](SKILL.md) 严控在 220 行以内，细则按单层索引拆入 `references/`；确定性语病、标点、数字和特征线索交由 Python 标准库零依赖脚本 `scripts/lint_zh.py` 预检和复检，屏蔽代码块、行内代码、数学公式、HTML、URL 与 Frontmatter。

## 目录结构

```text
zh-natural-writing/
├── SKILL.md                           # 核心行为合同与路由入口（≤ 220 行）
├── references/                        # 7 份按需加载的单层参考规范
├── assets/whitelist.json              # 中英混写、专名、语义符号与语境词白名单
├── scripts/
│   ├── lint_zh.py                     # 零依赖 Markdown 掩码确定性检查器
│   └── eval_metrics.py                # 原文 vs 改稿硬指标对比脚本
└── tests/                             # 结构门禁自测、脚本单测与 4 场景评测集
```

## 快速安装

将本仓库链接到你的 Agent Skill 目录（以通用 `~/.agents/skills` 为例）：

```bash
ln -s "$(pwd)" ~/.agents/skills/zh-natural-writing
```

## 脚本用法（Python 3 标准库零依赖）

### 1. 确定性中文预检 / 复检

```bash
# 默认按简体中文规范（zh-standard）检查并输出可读报告
python3 scripts/lint_zh.py path/to/doc.md

# 输出结构化 JSON 供 Agent 或流水线消费
python3 scripts/lint_zh.py path/to/doc.md --format json

# 切换为严格出版/国标档（gb-publish）或同时检查引用块
python3 scripts/lint_zh.py path/to/doc.md --profile gb-publish --check-quotes
```

退出码约定：存在 `error` 级硬错返回 `2`，仅有 `warning`/`style` 或无问题返回 `0`。

### 2. 改写前后硬指标核验

```bash
python3 scripts/eval_metrics.py original.md rewritten.md --scope bounded --format json
```

检查字数留存率、代码块/行内代码/URL/数字/直接引语及 `❌/✅/⚠️` 安全符号完整性，并对比翻案腔与标点密度变化。

## 运行全部测试

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```
