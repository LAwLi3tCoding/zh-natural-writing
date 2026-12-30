import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from eval_metrics import evaluate_pair  # noqa: E402


class TestEvalMetrics(unittest.TestCase):
    def test_detects_dropped_safety_symbols(self) -> None:
        orig = "急救禁忌：❌ 掐人中、❌ 喂水、✅ 让孩子侧卧。"
        bad_rew = "急救禁忌：掐人中、喂水、让孩子侧卧。"
        res = evaluate_pair(orig, bad_rew)
        self.assertFalse(res["passed"])
        self.assertIn("❌", res["dropped_safety_symbols"])
        self.assertIn("✅", res["dropped_safety_symbols"])

    def test_detects_fabricated_numbers(self) -> None:
        orig = "我们优化了重试策略，明显降低了重复请求。"
        bad_rew = "我们优化了重试策略，重复请求下降了 45%，P99 从 800 降到 120。"
        res = evaluate_pair(orig, bad_rew)
        self.assertFalse(res["passed"])
        self.assertIn("45%", res["added_numbers"])

    def test_detects_broken_code_and_inplace_shrink(self) -> None:
        orig = "运行 `python3 scripts/lint_zh.py doc.md` 检查文档，不要漏掉这一步，这是团队发布前必须执行的核验动作。"
        bad_rew = "运行脚本检查。"
        res = evaluate_pair(orig, bad_rew, scope="in-place")
        self.assertFalse(res["passed"])
        self.assertTrue(any("行内代码丢失" in f for f in res["hard_failures"]))
        self.assertTrue(any("85%" in f for f in res["hard_failures"]))

    def test_clean_rewrite_passes_and_reduces_signals(self) -> None:
        orig = (
            "真正的壁垒不是工具，而是取舍。核心是：我们对重试策略进行了调整工作，"
            "重复请求从 24 次降到了 7 次，全面赋能团队稳定性。详见 https://example.com/doc。"
        )
        good_rew = (
            "真正的壁垒在于取舍。我们调整了重试策略，重复请求从 24 次降到了 7 次。"
            "详见 https://example.com/doc。"
        )
        res = evaluate_pair(orig, good_rew, scope="structural")
        self.assertTrue(res["passed"], f"Unexpected hard failures: {res['hard_failures']}")
        self.assertGreater(res["signals_before"]["antithesis_count"], res["signals_after"]["antithesis_count"])
        self.assertGreater(res["signals_before"]["weak_verb_count"], res["signals_after"]["weak_verb_count"])
        self.assertGreater(res["signals_before"]["buzzword_count"], res["signals_after"]["buzzword_count"])

    def test_inline_code_url_in_chinese_parens_and_bounded_appendix_numbers(self) -> None:
        orig = "在测试环境（`https://sandbox.example.com/v2/callback`）验证签名，耗时 180 ms。"
        rew = "灰度期间在测试环境（`https://sandbox.example.com/v2/callback`）同时验证签名，耗时 180 ms。"
        res = evaluate_pair(orig, rew, scope="in-place")
        self.assertTrue(res["passed"], f"Unexpected URL false positive: {res['hard_failures']}")

        orig_b = "在当今时代背景下，缓存稳定性至关重要。高峰期占用 41.6 GB。"
        rew_b = (
            "高峰期占用 41.6 GB。\n\n"
            "### 建议删除（待确认）\n"
            "1. 原文：“在当今时代背景下，缓存稳定性至关重要。”——理由：空洞开场。\n"
            "2. 第二条核对项示例。\n"
        )
        res_b = evaluate_pair(orig_b, rew_b, scope="bounded")
        self.assertTrue(res_b["passed"], f"Unexpected bounded appendix false positive: {res_b['hard_failures']}")

    def test_number_formatting_normalization_and_double_backtick_inline_code(self) -> None:
        orig = "峰值约 3000 QPS，成功率 85%，运行 ``echo `date` `` 检查。"
        rew = "峰值约 3,000 QPS，成功率 85 %，运行 ``echo `date` `` 检查。"
        res = evaluate_pair(orig, rew, scope="in-place")
        self.assertTrue(res["passed"], f"Unexpected formatting false positive: {res['hard_failures']}")

        bad_code_rew = "峰值约 3,000 QPS，成功率 85%，运行 ``echo `time` `` 检查。"
        res_bad = evaluate_pair(orig, bad_code_rew, scope="in-place")
        self.assertFalse(res_bad["passed"])
        self.assertTrue(any("行内代码丢失" in f for f in res_bad["hard_failures"]))

    def test_inplace_sentence_drop_emits_advisory(self) -> None:
        orig = "第一句交代背景事实，包含核心服务路径与端口约束。第二句交代监控阈值与恢复指标。"
        rew = "第一句交代背景事实，包含核心服务路径与端口约束以及监控阈值与恢复指标。"
        res = evaluate_pair(orig, rew, scope="in-place")
        self.assertEqual(res["original_sentences"], 2)
        self.assertEqual(res["rewritten_sentences"], 1)
        self.assertTrue(any("句数减少" in a for a in res["advisories"]))


if __name__ == "__main__":
    unittest.main()
