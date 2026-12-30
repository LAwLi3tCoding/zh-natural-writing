import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from lint_zh import lint_text  # noqa: E402

SUITE_PATH = ROOT / "tests" / "evals" / "public-benchmark-supplement.json"


class TestPublicEvalSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = json.loads(SUITE_PATH.read_text(encoding="utf-8"))

    def test_suite_schema_counts_and_apache_attribution(self) -> None:
        self.assertEqual(self.data["schema_version"], "1.0")
        tracks = self.data["tracks"]
        fcgec = tracks["fcgec_diction_word_order"]
        wmt = tracks["wmt24pp_en2zh"]
        wb = tracks["writingbench_zh_drafting"]

        self.assertEqual(len(fcgec), 24)
        self.assertEqual(len(wmt), 12)
        self.assertEqual(len(wb), 12)

        all_ids: set[str] = set()
        for item in fcgec + wmt + wb:
            self.assertEqual(item["license"], "Apache-2.0")
            self.assertTrue(item["source_dataset"])
            self.assertTrue(item["source_id"])
            self.assertNotIn(item["id"], all_ids, f"Duplicate id: {item['id']}")
            all_ids.add(item["id"])

        for item in fcgec:
            self.assertTrue(item["input"].strip())
            self.assertTrue(item["reference"].strip())
            if item["error_type"] == "CLEAN":
                self.assertEqual(item["input"], item["reference"])
            else:
                self.assertNotEqual(item["input"], item["reference"])

        for item in wmt:
            self.assertTrue(item["source_en"].strip())
            self.assertTrue(item["reference_zh"].strip())

        for item in wb:
            self.assertTrue(item["prompt"].strip())
            self.assertIsInstance(item["checklist"], list)
            self.assertGreaterEqual(len(item["checklist"]), 1)

    def test_zero_lint_errors_on_fcgec_clean_and_wmt_references(self) -> None:
        fcgec_clean = [
            item
            for item in self.data["tracks"]["fcgec_diction_word_order"]
            if item["error_type"] == "CLEAN"
        ]
        self.assertEqual(len(fcgec_clean), 4)
        for item in fcgec_clean:
            errors = [f for f in lint_text(item["input"]) if f.severity == "error"]
            self.assertEqual(errors, [], f"Unexpected lint error on FCGEC CLEAN {item['id']}: {errors}")

        for item in self.data["tracks"]["wmt24pp_en2zh"]:
            errors = [f for f in lint_text(item["reference_zh"]) if f.severity == "error"]
            self.assertEqual(errors, [], f"Unexpected lint error on WMT reference {item['id']}: {errors}")

    def test_lint_catches_deterministic_fcgec_redundancy_and_negation(self) -> None:
        by_id = {item["id"]: item for item in self.data["tracks"]["fcgec_diction_word_order"]}
        # FCGEC-ILL-01 contains "切忌不要" -> must trigger GRAM-REDUNDANT
        ill_ids = [f.rule_id for f in lint_text(by_id["FCGEC-ILL-01"]["input"])]
        self.assertIn("GRAM-REDUNDANT", ill_ids)


if __name__ == "__main__":
    unittest.main()
