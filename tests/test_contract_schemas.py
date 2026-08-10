import json
from pathlib import Path
import unittest


try:
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover - optional development dependency
    Draft202012Validator = None


WORKSPACE = Path(__file__).resolve().parents[1]
CONTRACTS_DIR = WORKSPACE / "data-analysis" / "contracts"


@unittest.skipUnless(Draft202012Validator, "jsonschema is not installed")
class ContractSchemaTests(unittest.TestCase):
    def test_all_contracts_are_valid_draft_2020_12_schemas(self):
        schemas = sorted(CONTRACTS_DIR.glob("*.schema.json"))
        self.assertGreater(len(schemas), 0)
        for path in schemas:
            with self.subTest(path=path.name):
                schema = json.loads(path.read_text(encoding="utf-8"))
                Draft202012Validator.check_schema(schema)


if __name__ == "__main__":
    unittest.main()
