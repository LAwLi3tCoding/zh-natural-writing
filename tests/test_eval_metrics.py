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


if __name__ == "__main__":
    unittest.main()
