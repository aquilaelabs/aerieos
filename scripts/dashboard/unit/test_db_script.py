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

    def test_a_failure_takes_back_the_tables_and_columns_it_made(self):
        db.script("CREATE TABLE kept (x INTEGER);\n")
        with self.assertRaises(sqlite3.Error):
            db.script("CREATE TABLE half (x INTEGER);\n\nALTER TABLE kept ADD COLUMN y TEXT;\n\n"
                      "INSERT INTO nowhere (x) VALUES (3);\n", 47, "0047_broken.sql")
        self.assertEqual(db._rows("SELECT name FROM sqlite_master WHERE name = 'half'"), [], "the table it made is gone with it")
        self.assertEqual([r["name"] for r in db._rows("PRAGMA table_info(kept)")], ["x"], "and the column")
        self.assertEqual(db._rows("SELECT version FROM schema_migrations WHERE version = 47"), [])
        # Put right, the same file runs: nothing of the first try is in its way.
        db.script("CREATE TABLE half (x INTEGER);\n\nALTER TABLE kept ADD COLUMN y TEXT;\n", 47, "0047_mended.sql")
        self.assertEqual([r["name"] for r in db._rows("PRAGMA table_info(kept)")], ["x", "y"])

    def test_a_schema_file_that_fails_half_way_leaves_the_next_start_nothing_to_trip_on(self):
        files = os.path.join(self.tmp, "migrations")
        os.makedirs(files)
        self.addCleanup(setattr, db, "MIGRATIONS", db.MIGRATIONS)
        db.MIGRATIONS = db.Path(files)
        with open(os.path.join(files, "9001_more.sql"), "w", encoding="utf-8") as f:
            f.write("CREATE TABLE more (x INTEGER);\n\nALTER TABLE more ADD COLUMN y TEXT;\n\nALTER TABLE nowhere ADD COLUMN z TEXT;\n")
        with self.assertRaises(sqlite3.Error):
            db.migrate()
        self.assertEqual(db._rows("SELECT name FROM sqlite_master WHERE name = 'more'"), [])
        self.assertEqual(db._rows("SELECT version FROM schema_migrations WHERE version = 9001"), [])
        with open(os.path.join(files, "9001_more.sql"), "w", encoding="utf-8") as f:
            f.write("CREATE TABLE more (x INTEGER);\n\nALTER TABLE more ADD COLUMN y TEXT;\n")
        db.migrate()
        self.assertEqual([r["name"] for r in db._rows("PRAGMA table_info(more)")], ["x", "y"])
        self.assertEqual(len(db._rows("SELECT version FROM schema_migrations WHERE version = 9001")), 1)


if __name__ == "__main__":
    unittest.main()
