import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from lint_zh import lint_text  # noqa: E402


class TestLintZh(unittest.TestCase):
    def _rule_ids(self, text: str, **kwargs) -> list[str]:
        return [f.rule_id for f in lint_text(text, **kwargs)]

    def test_zero_false_positives_on_markdown_code_math_urls_and_quotes(self) -> None:
        doc = """---
title: "测试Frontmatter...3百个"
---

# 正常标题

这里有行内代码 `foo("测试...原因是因为造成")`，还有链接 [说明](https://example.com/api/v1/做为/3百) 以及裸链 https://example.com/a--b。

数学公式 $x + y = 100%$ 不会触发检查：

$$
a = 3 + 5
$$

```python
# 代码块里的 "中文" 和 原因是算法造成的 必须完全跳过
msg = "做为阀值...3百"
```

> 引用原文里的“原因是历史造成的”和 3、4 个默认跳过，避免改写他人原话。

穿 T恤 买 A股 用 U盘，高热惊厥急救：❌ 掐人中、❌ 喂水、✅ 让孩子侧卧。
"""
        findings = lint_text(doc, profile="zh-standard")
        errors = [f for f in findings if f.severity == "error"]
        self.assertEqual(errors, [], f"Unexpected errors on masked Markdown: {errors}")
        space_hints = [f for f in findings if f.rule_id in ("STYLE-SPACE-ZH-EN", "STYLE-SPACE-PUNCT")]
        self.assertEqual(space_hints, [], f"Masked inline code or whitelist terms should not trigger spacing hints: {space_hints}")

    def test_inline_code_adjacent_to_fullwidth_punctuation_has_no_false_positive(self) -> None:
        doc = "无源论断默认 `audit-only`。（如 `❌` `✅` `⚠️`），但真实多余空格仍检：编号 20260400 。\n"
        punct_hints = [f for f in lint_text(doc) if f.rule_id == "STYLE-SPACE-PUNCT"]
        self.assertEqual(len(punct_hints), 1)
        self.assertIn("0 。", punct_hints[0].match)

    def test_blockquotes_checked_when_flag_enabled(self) -> None:
        doc = "> 原因是历史原因造成的。\n"
        self.assertEqual(self._rule_ids(doc, check_quotes=False), [])
        self.assertIn("GRAM-BLEND-01", self._rule_ids(doc, check_quotes=True))

    def test_disable_pragmas(self) -> None:
        doc = """<!-- zh-lint-disable-next-line -->
原因是退避策略造成的。
<!-- zh-lint-disable -->
大约 10 分钟左右，做为阀值。
<!-- zh-lint-enable -->
这是正常中文句子。
"""
        self.assertEqual(lint_text(doc), [])

    def test_deterministic_grammar_and_punctuation_errors(self) -> None:
        cases = [
            ("通过我们优化队列，使吞吐量翻倍。", "GRAM-SUBJ-01"),
            ("回顾本次故障，通过调整限流策略，使错误率下降。", "GRAM-SUBJ-01"),
            ("原因是退避算法优化造成的。", "GRAM-BLEND-01"),
            ("本着高效务实为原则开展工作。", "GRAM-BLEND-01"),
            ("大约 20 分钟左右完成。", "GRAM-BLEND-01"),
            ("根据监控数据显示延迟下降。", "GRAM-COLL-01"),
            ("涵盖订单和及其关联服务。", "GRAM-COLL-01"),
            ('点击"确定"按钮继续。', "TYPO-QUOTE-ASCII"),
            ("这里用“弯引号”，那里用「直角引号」。", "TYPO-QUOTE-MIX"),
            ("参考《安全规范》、《管理指引》执行。", "TYPO-PUNCT-ENUM"),
            ("（一）、总体方案如下。", "TYPO-PUNCT-ENUM"),
            ("预计需要 3、4 个月完成。", "TYPO-PUNCT-ENUM"),
            ("请求超时了...请重试。", "TYPO-PUNCT-ELLIPSIS"),
            ("答案很简单--减少依赖。", "TYPO-PUNCT-DASH"),
            ("这个问题太严重了！！", "TYPO-PUNCT-REPEAT"),
            ("新增 3百 台服务器。", "NUM-MIX-01"),
            ("命中率维持在 5.3~9.8% 之间。", "NUM-PCT-RANGE"),
            ("旋转角度为 45 °。", "NUM-ANGLE-SPACE"),
            ("延迟缩小了 3 倍，且不超过 100 ms 以上。", "NUM-LOGIC-01"),
            ("本次治理旨在加强合规水平，并提高基础研究。", "GRAM-COLL-02"),
            ("车站标志标识系统可以堪称一流，切忌不要误删。", "GRAM-REDUNDANT"),
            ("修改告警阀值后重新布署。", "WORD-TYPO-01"),
        ]
        for text, expected_rule in cases:
            with self.subTest(text=text, expected=expected_rule):
                ids = self._rule_ids(text)
                self.assertIn(expected_rule, ids)

    def test_long_attributive_and_literal_translation_warnings(self) -> None:
        text = (
            "这是一个能够帮助忙碌的管理者在三分钟内快速理解团队本周产出和风险的高效载体。"
            "当系统启动的时候，请以一种高效的方式作出决定，不要犹豫去联系我们，它充当着核心角色。"
        )
        ids = self._rule_ids(text)
        self.assertIn("DEAI-LONG-ATTR", ids)
        self.assertIn("TRANS-LITERAL", ids)

        shell_ids = self._rule_ids("在当前数字化转型的背景下，随着大模型技术的快速发展，这在某种程度上改变了团队协作。")
        self.assertEqual(shell_ids.count("TRANS-LITERAL"), 3)

        nominal_ids = self._rule_ids("排障所需的时间很长，且在一个人的上下文里难以避免发生数据损坏的情况，请求需具备幂等性。")
        self.assertEqual(nominal_ids.count("TRANS-LITERAL"), 4)

    def test_honorific_and_indirect_qmark_warnings(self) -> None:
        text = "我向贵司垂询接口方案，我定当鼎力相助。我也不清楚配置为什么会失效？"
        ids = self._rule_ids(text)
        self.assertIn("WORD-HONORIFIC", ids)
        self.assertIn("TYPO-PUNCT-QMARK", ids)

    def test_memory_leak_has_no_false_positive_while_secret_leak_flags(self) -> None:
        self.assertEqual(self._rule_ids("本周修复了 2 个内存泄漏和连接泄漏问题。"), [])
        self.assertIn("WORD-CONFUSE", self._rule_ids("严防工作秘密泄漏和客户数据泄漏。"))

    def test_pseudo_oral_collocation_warning(self) -> None:
        ids = self._rule_ids(
            "页分裂、脏页和磁盘占用都会上去，订单和支付记录也能对得上，上线前先把这股慌用掉。"
        )
        self.assertEqual(ids.count("COLL-PSEUDO-ORAL"), 3)
        cluster_ids = self._rule_ids("这几问答得上就算过关，答不上来磨提示词也补不上，标不出的先别合。")
        self.assertIn("COLL-PSEUDO-ORAL", cluster_ids)

    def test_staccato_telegraph_style_hint(self) -> None:
        body = (
            "核心场景是订单异步通知。团队对维护成本敏感。该场景峰值约三千。候选是两个队列。压测尚未进行。"
            + "这是补充的技术背景说明文字用于达到段落长度检测门槛，说明系统当前部署形态与约束边界。" * 4
        )
        self.assertIn("STYLE-STACCATO", self._rule_ids(body))

    def test_warnings_and_profiles(self) -> None:
        text = (
            "真正的壁垒不是技术，而是认知。核心是：我们对重试策略进行了调整工作，"
            "缓存预热导致 QPS 翻倍，全面赋能业务增长，采集和清洗和存储和展示数据，"
            "截止 8 月底启动Windows系统，成功率 85%。"
        )
        std_ids = self._rule_ids(text, profile="zh-standard")
        for expected in (
            "DEAI-ANTITHESIS",
            "DEAI-COLON-CLUE",
            "DEAI-WEAK-VERB",
            "COLL-CAUSE-POS",
            "DEAI-BUZZWORD",
            "COLL-HE-CHAIN",
            "WORD-CONFUSE",
            "STYLE-SPACE-ZH-EN",
        ):
            self.assertIn(expected, std_ids)
        self.assertNotIn("STYLE-PCT-SPACE", std_ids)

        pub_ids = self._rule_ids(text, profile="gb-publish")
        self.assertIn("STYLE-PCT-SPACE", pub_ids)
        self.assertNotIn("STYLE-SPACE-ZH-EN", pub_ids)

    def test_density_style_hints_only_above_threshold(self) -> None:
        # >300 CJK chars with 3 dashes -> >2.0 per 1k
        body = "这是正常的中文技术说明文字。" * 25 + "第一点——说明。第二点——说明。第三点——说明。"
        ids = self._rule_ids(body)
        self.assertIn("STYLE-DENSITY-DASH", ids)

    def test_v05_false_friends_and_awkward_tech_verbs_without_false_positives(self) -> None:
        bad = "先审计你的网站，再用共享秘密加密，按前缀把记录查回来。"
        ids = self._rule_ids(bad)
        self.assertIn("TRANS-LITERAL", ids)
        self.assertIn("COLL-PSEUDO-ORAL", ids)

        clean = "发布系统记录安全审计日志，通过临时会话密钥加密传输，并按前缀查询历史记录。"
        clean_ids = self._rule_ids(clean)
        self.assertNotIn("TRANS-LITERAL", clean_ids)
        self.assertNotIn("COLL-PSEUDO-ORAL", clean_ids)

    def test_v06_bold_leadin_period_style_hint(self) -> None:
        self.assertIn("STYLE-BOLD-PERIOD", self._rule_ids("- **核心能力。** 支持本地存储。"))
        self.assertNotIn("STYLE-BOLD-PERIOD", self._rule_ids("- **核心能力**：支持本地存储。"))

    def test_quoted_metalinguistic_example_has_no_false_positive(self) -> None:
        self.assertNotIn("GRAM-BLEND-01", self._rule_ids("规则预检适合处理语法杂糅，例如“大约 10 页左右”。"))
        self.assertNotIn("NUM-LOGIC-01", self._rule_ids("原文中的“缩小了 3 倍”表述有歧义，需核对原数据。"))
        self.assertIn("GRAM-BLEND-01", self._rule_ids("这份报告大约 10 页左右。"))
        self.assertIn("NUM-LOGIC-01", self._rule_ids("优化后平均耗时缩小了 3 倍。"))
        self.assertIn("TYPO-PUNCT-ENUM", self._rule_ids("例如“甲”、“乙”两种写法。"))
        self.assertNotIn("TYPO-PUNCT-ENUM", self._rule_ids("覆盖新闻（3）、文学（3）、社媒（3）三类样本。"))

    def test_table_cells_and_multiline_html_comments_have_no_false_positive(self) -> None:
        doc = """| 错误 | 改法 A | 改法 B |
|---|---|---|
| 举例 | 原因是…… | 是由……造成的 |
| 概数 | 大约…… | ……左右 |

<!--
多行注释里的原因是算法造成的，阀值，3百个，必须完全忽略。
-->

正常中文说明。
"""
        self.assertEqual(lint_text(doc), [])

    def test_bold_period_only_flags_leadin_and_fullspace_flags(self) -> None:
        self.assertEqual(
            [f for f in lint_text("核心铁律：**宁留一点模板感，不造半个假事实。** 改写先保真。") if f.rule_id == "STYLE-BOLD-PERIOD"],
            [],
        )
        self.assertEqual(
            [f for f in lint_text("**优先查清那 3 秒花在了哪里。** 如果是资源竞争导致的偶发慢请求，再另行处理。") if f.rule_id == "STYLE-BOLD-PERIOD"],
            [],
        )
        self.assertIn("STYLE-BOLD-FULLSPACE", self._rule_ids("- **核心能力**\u3000支持本地存储。"))

    def test_single_em_dash_pct_between_and_corner_quotes(self) -> None:
        self.assertIn("TYPO-DASH-SINGLE", self._rule_ids("时间 10:00 — 服务已恢复。"))
        self.assertNotIn("TYPO-DASH-SINGLE", self._rule_ids("按 GB/T 15834—2011 标点规范执行。"))
        self.assertNotIn("TYPO-DASH-SINGLE", self._rule_ids("汉语注重话题—说明结构。"))
        self.assertNotIn("TYPO-DASH-SINGLE", self._rule_ids("| — 自然度 | 4.60 |"))
        self.assertIn("NUM-PCT-RANGE", self._rule_ids("命中率维持在 5.3%～9.8% 之间。"))
        self.assertIn("TYPO-QUOTE-CORNER", self._rule_ids("这里全部使用了「直角引号」。"))

    def test_activated_whitelist_tech_case_ctx_buzzwords_and_dedup(self) -> None:
        ids = self._rule_ids("我们把服务部署在 github 上，使用 postgresql 和 grpc 通信。")
        self.assertEqual(ids.count("TYPO-TECH-CASE"), 3)
        self.assertNotIn("TYPO-TECH-CASE", self._rule_ids("部署在 GitHub 上，使用 PostgreSQL 和 gRPC 通信。"))

        # Longest-first buzzword dedup: 全链路赋能 should only trigger once, not again for 赋能
        buzz_ids = self._rule_ids("本次升级实现全链路赋能。")
        self.assertEqual(buzz_ids.count("DEAI-BUZZWORD"), 1)

        # Tier 2 context-dependent buzzwords: 1 hit is fine, >=2 in short line warns
        self.assertNotIn("DEAI-CTX-BUZZWORD", self._rule_ids("告警系统需要形成检测与止损闭环。"))
        self.assertIn("DEAI-CTX-BUZZWORD", self._rule_ids("围绕核心场景打通全链路闭环体系，对齐颗粒度。"))

    def test_cli_supports_directory_and_fail_on_warning(self) -> None:
        import io
        import tempfile
        from contextlib import redirect_stdout
        from lint_zh import main as lint_main

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "clean.md").write_text("这是干净的中文说明。\n", encoding="utf-8")
            (p / "warn.md").write_text("真正的壁垒不是工具，而是判断。\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_err = lint_main([str(p), "--no-update-check"])
            self.assertEqual(rc_err, 0)
            self.assertIn("TOTAL (2 files, PASS)", buf.getvalue())

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc_warn = lint_main([str(p), "--fail-on", "warning", "--no-update-check"])
            self.assertEqual(rc_warn, 2)


if __name__ == "__main__":
    unittest.main()
