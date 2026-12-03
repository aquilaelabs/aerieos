"""db.script: a numbered migration's SQL (statemigrations/NNNN_*.sql)
run in one transaction, all of it or none."""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import db  # noqa: E402


class Script(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dbscript-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        db.configure(state=os.path.join(self.tmp, "state"))

    def test_all_of_it_or_none(self):
        # Statements apart by a blank line, migrations/0001's contract.
        db.script("CREATE TABLE kept (x INTEGER);\n\nINSERT INTO kept (x) VALUES (1);\n")
        self.assertEqual(db._rows("SELECT x FROM kept"), [{"x": 1}])
        with self.assertRaises(sqlite3.Error):
            db.script("INSERT INTO kept (x) VALUES (2);\n\nINSERT INTO nowhere (x) VALUES (3);\n")
        self.assertEqual(db._rows("SELECT x FROM kept"), [{"x": 1}], "the half that ran is rolled back")

    def test_one_run_by_its_number_is_recorded_in_the_database_itself(self):
        db.script("CREATE TABLE kept (x INTEGER);\n", 45, "0045_kept.sql")
        self.assertEqual(db._rows("SELECT version, name FROM schema_migrations WHERE version = 45"), [{"version": 45, "name": "0045_kept.sql"}])
        # One that fails records nothing, and what it did is rolled back with it.
        with self.assertRaises(sqlite3.Error):
            db.script("INSERT INTO kept (x) VALUES (2);\n\nINSERT INTO nowhere (x) VALUES (3);\n", 46, "0046_broken.sql")
        self.assertEqual(db._rows("SELECT version FROM schema_migrations WHERE version = 46"), [])
        self.assertEqual(db._rows("SELECT x FROM kept"), [])
        # Run again (a fresh install's schema files run under the stamp it has): one row.
        db.script("CREATE TABLE IF NOT EXISTS kept (x INTEGER);\n", 45, "0045_kept.sql")
        self.assertEqual(len(db._rows("SELECT version FROM schema_migrations WHERE version = 45")), 1)


if __name__ == "__main__":
    unittest.main()
