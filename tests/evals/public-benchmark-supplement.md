# 公开基准补充评测集说明（Public Benchmark Supplement）

[public-benchmark-supplement.json](public-benchmark-supplement.json) 为 `tests/evals/` 的公开补充评测集，共 **48 道**样本，全部抽自 **Apache-2.0** 开源数据集并保留原始来源编号，用于补齐母语用词语序纠错、英译中去翻译腔与多领域中文起草三类评测维度。

## 组成与来源

| 子集 Track | 题量 | 上游来源（Apache-2.0） | 考察重点 |
|---|---:|---|---|
| `fcgec_diction_word_order` | 24 | [xlxwalex/FCGEC](https://github.com/xlxwalex/FCGEC)（`data/FCGEC_valid.json`） | 中文母语用词搭配 `IWC`（6）、语序不当 `IWO`（6）、句式杂糅 `SC`（4）、成分赘余 `CR`（2）、不合逻辑 `ILL`（2）与无病句阴性对照 `CLEAN`（4），每条附标准改法 |
| `wmt24pp_en2zh` | 12 | [google/wmt24pp](https://huggingface.co/datasets/google/wmt24pp)（`en-zh_CN`） | 新闻（3）、文学（3）、社媒（3）、口语（3）四类英译中，每条附英文原文与人工后编辑中文参考，专测语序倒挂与半熟直译词 |
| `writingbench_zh_drafting` | 12 | [X-PLUG/WritingBench](https://github.com/X-PLUG/WritingBench)（`style_subset_C.jsonl`） | 学术工程（3）、金融商业（3）、文学艺术（3）、营销文旅（3）四类中文起草题，每条附上游风格评估清单 `checklist` |

## 使用方式

1. **脚本回归与防误报门禁**：[test_public_eval_suite.py](../test_public_eval_suite.py) 会自动校验数据结构、开源归属，并在 `FCGEC CLEAN` 阴性原句与 `WMT24++` 人工参考译文上验证 `scripts/lint_zh.py` 零硬错误报。
2. **模型 A/B 与轻校/翻译评测**：
   - `fcgec_diction_word_order`：逐条跑 `轻校` 模式，核对是否准确修掉用词/语序/杂糅问题，同时在 4 条 `CLEAN` 原句上做到不手痒乱改。
   - `wmt24pp_en2zh`：输入 `source_en` 做英译中，对照 `reference_zh` 与 [blind-rubric.md](blind-rubric.md) 评估语序顺畅度与去翻译腔表现。
   - `writingbench_zh_drafting`：输入 `prompt` 起草，结合 `checklist`、`scripts/lint_zh.py` 及双盲评审核验成稿自然度与约束完成度。
