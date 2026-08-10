from pathlib import Path
import re
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
SKILLS_DIR = WORKSPACE / "skills"
EXPECTED = {
    "request-planning",
    "sql-query",
    "data-quality",
    "experiment-analysis",
    "anomaly-attribution",
    "report-generation",
}


class SpecializedSkillTests(unittest.TestCase):
    def test_skill_packages_have_contract_sections_and_unique_names(self):
        names = set()
        for directory_name in sorted(EXPECTED):
            path = SKILLS_DIR / directory_name / "SKILL.md"
            self.assertTrue(path.is_file(), path)
            content = path.read_text(encoding="utf-8")
            name_match = re.search(r"(?m)^name: ([a-z0-9-]+)$", content)
            description_match = re.search(r"(?m)^description: (.+)$", content)
            self.assertIsNotNone(name_match, path)
            self.assertIsNotNone(description_match, path)
            self.assertNotIn(name_match.group(1), names)
            names.add(name_match.group(1))
            self.assertIn("## Inputs", content)
            self.assertIn("## Failure Handling", content)
            self.assertRegex(content, r"## (Output|Decision|Interpretation|Hard Constraint)")

        self.assertEqual(names, EXPECTED)


if __name__ == "__main__":
    unittest.main()
