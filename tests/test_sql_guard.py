import sys
from pathlib import Path
import unittest


SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "data-analyst" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from sql_guard import SQLGuardError, prepare_readonly_sql  # noqa: E402


class SQLGuardTests(unittest.TestCase):
    def test_wraps_select_with_max_rows(self):
        guarded = prepare_readonly_sql("SELECT id FROM users", max_rows=25)
        self.assertIn("SELECT id FROM users", guarded)
        self.assertTrue(guarded.endswith("LIMIT 25;"))

    def test_allows_cte_select(self):
        guarded = prepare_readonly_sql("WITH active AS (SELECT id FROM users) SELECT * FROM active")
        self.assertIn("WITH active", guarded)

    def test_allows_metadata_statements(self):
        self.assertEqual(prepare_readonly_sql("SHOW TABLES"), "SHOW TABLES;")
        self.assertEqual(prepare_readonly_sql("DESCRIBE users;"), "DESCRIBE users;")

    def test_allows_keyword_inside_string(self):
        guarded = prepare_readonly_sql("SELECT 'delete from users' AS example")
        self.assertIn("'delete from users'", guarded)

    def test_allows_keyword_inside_comment(self):
        guarded = prepare_readonly_sql("-- update users\nSELECT id FROM users")
        self.assertIn("SELECT id FROM users", guarded)

    def test_rejects_write_statements(self):
        for query in (
            "UPDATE users SET active = 1",
            "DELETE FROM users",
            "DROP TABLE users",
            "WITH old AS (SELECT id FROM users) DELETE FROM users",
        ):
            with self.subTest(query=query), self.assertRaises(SQLGuardError):
                prepare_readonly_sql(query)

    def test_rejects_multiple_statements(self):
        with self.assertRaises(SQLGuardError):
            prepare_readonly_sql("SELECT 1; SELECT 2")

    def test_rejects_select_into(self):
        with self.assertRaises(SQLGuardError):
            prepare_readonly_sql("SELECT * INTO backup_users FROM users")

    def test_rejects_side_effect_function(self):
        with self.assertRaises(SQLGuardError):
            prepare_readonly_sql("SELECT SLEEP(10)")

    def test_rejects_mysql_executable_comment(self):
        with self.assertRaises(SQLGuardError):
            prepare_readonly_sql("SELECT 1 /*!50000 INTO OUTFILE '/tmp/result' */")

    def test_rejects_non_positive_limit(self):
        with self.assertRaises(SQLGuardError):
            prepare_readonly_sql("SELECT 1", max_rows=0)


if __name__ == "__main__":
    unittest.main()
