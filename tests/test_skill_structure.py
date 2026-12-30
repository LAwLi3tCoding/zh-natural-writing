import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestSkillStructure(unittest.TestCase):
    def test_skill_md_exists_and_line_limit(self) -> None:
        skill_md = ROOT / "SKILL.md"
        self.assertTrue(skill_md.is_file(), "SKILL.md must exist at repository root")
        text = skill_md.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertLessEqual(
            len(lines),
            220,
            f"SKILL.md has {len(lines)} lines, exceeding the 220-line progressive-disclosure budget",
        )
        self.assertLessEqual(
            len(text),
            6500,
            f"SKILL.md has {len(text)} chars, exceeding the 6500-char active-attention density budget",
        )

    def test_skill_frontmatter_fields(self) -> None:
        content = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", content, flags=re.S)
        self.assertIsNotNone(m, "SKILL.md must start with YAML frontmatter")
        fm = m.group(1)
        self.assertRegex(fm, r"(?m)^name:\s*zh-natural-writing\s*$")
        self.assertRegex(fm, r"(?m)^description:\s*.+$")

    def test_all_relative_links_in_skill_md_exist(self) -> None:
        content = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", content)
        self.assertGreaterEqual(len(links), 6, "SKILL.md should link to all reference modules")
        for rel in links:
            if rel.startswith(("http://", "https://", "#")):
                continue
            target = (ROOT / rel).resolve()
            self.assertTrue(target.is_file(), f"Broken relative link in SKILL.md: {rel}")

    def test_references_single_layer_no_broken_links(self) -> None:
        ref_dir = ROOT / "references"
        ref_files = sorted(ref_dir.glob("*.md"))
        self.assertEqual(len(ref_files), 7, "Expected 7 single-layer reference files")
        for rf in ref_files:
            text = rf.read_text(encoding="utf-8")
            # Enforce 1-layer reference depth: references should not chain to other references
            nested = re.findall(r"\[[^\]]+\]\(([^)]+\.md)\)", text)
            self.assertEqual(nested, [], f"Reference file {rf.name} must stay single-layer (no chained .md links)")

    def test_whitelist_json_schema(self) -> None:
        wl_path = ROOT / "assets" / "whitelist.json"
        data = json.loads(wl_path.read_text(encoding="utf-8"))
        for key in (
            "mixed_zh_en_terms",
            "case_sensitive_tech_terms",
            "protected_semantic_symbols",
            "context_dependent_buzzwords",
            "default_deconstruct_buzzwords",
        ):
            self.assertIn(key, data)
            self.assertIsInstance(data[key], list)
            self.assertGreater(len(data[key]), 0)

    def test_skill_md_self_lint_has_zero_errors(self) -> None:
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        from lint_zh import lint_text

        content = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        errors = [f for f in lint_text(content) if f.severity == "error"]
        self.assertEqual(errors, [], f"SKILL.md must have 0 lint_zh errors: {errors}")


if __name__ == "__main__":
    unittest.main()
