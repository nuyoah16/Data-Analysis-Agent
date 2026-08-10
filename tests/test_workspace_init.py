import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
INIT_SCRIPT = WORKSPACE / "skills" / "data-analyst" / "scripts" / "data-init.sh"


class WorkspaceInitTests(unittest.TestCase):
    def test_initializes_explicit_data_analysis_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            destination = Path(temp_dir) / "custom-analysis"
            environment = os.environ.copy()
            environment["DATA_ANALYSIS_DIR"] = str(destination)
            result = subprocess.run(
                [str(INIT_SCRIPT)],
                check=False,
                capture_output=True,
                text=True,
                env=environment,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            for relative_path in (
                "data",
                "queries/template-exploration.sql",
                "reports/template-analysis.md",
                "scripts/analyze_template.py",
                "data-quality-checklist.md",
            ):
                self.assertTrue((destination / relative_path).exists(), relative_path)


if __name__ == "__main__":
    unittest.main()
