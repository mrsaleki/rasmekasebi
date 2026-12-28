import pathlib
import sqlite3
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class SchemaMigrationTests(unittest.TestCase):
    def _connect(self):
        connection = sqlite3.connect(":memory:")
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def test_fresh_schema_contains_support_context_tables_and_columns(self):
        connection = self._connect()
        connection.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        columns = {row[1] for row in connection.execute("PRAGMA table_info(support_tickets)")}
        self.assertTrue({"application_user_name", "application_username", "license_days_remaining", "modules_json"}.issubset(columns))
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"support_tickets", "ticket_messages", "user_sessions", "processed_updates",
                         "customer_support_profiles", "pending_support_contexts"}.issubset(tables))
        connection.close()

    def test_existing_database_migrates_without_losing_ticket_rows(self):
        connection = self._connect()
        original = (ROOT / "schema.sql").read_text(encoding="utf-8")
        original = original.replace("  application_user_name TEXT,\n", "")
        original = original.replace("  application_username TEXT,\n", "")
        original = original.replace("  modules_json TEXT NOT NULL DEFAULT '[]',\n", "")
        original = original.replace("  license_days_remaining TEXT NOT NULL DEFAULT '',\n", "")
        original = original.split("-- Approved and expiring desktop metadata profile")[0]
        connection.executescript(original)
        connection.execute(
            "INSERT INTO support_tickets(ticket_code,created_at,updated_at,latest_message_at,status,bale_chat_id,bale_user_id,topic,description) "
            "VALUES('ALM-2026-KEEP','now','now','now','open','123','123','آزمایش','سابقه باید بماند')"
        )
        connection.executescript((ROOT / "migrations/0002_application_user_metadata.sql").read_text(encoding="utf-8"))
        connection.executescript((ROOT / "migrations/0003_support_context_link.sql").read_text(encoding="utf-8"))
        connection.executescript((ROOT / "migrations/0005_license_days_remaining.sql").read_text(encoding="utf-8"))
        columns = {row[1] for row in connection.execute("PRAGMA table_info(support_tickets)")}
        self.assertTrue({"application_user_name", "application_username", "license_days_remaining", "modules_json"}.issubset(columns))
        self.assertEqual(
            connection.execute("SELECT description FROM support_tickets WHERE ticket_code='ALM-2026-KEEP'").fetchone()[0],
            "سابقه باید بماند",
        )
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"customer_support_profiles", "pending_support_contexts"}.issubset(tables))
        connection.close()


if __name__ == "__main__":
    unittest.main()
