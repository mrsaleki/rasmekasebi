-- ALMAS Service: approved desktop-context handoff and module metadata.
-- Apply ONCE to the existing D1 database that already has migration 0002.
-- For a new database, use the updated schema.sql instead of applying this file.
ALTER TABLE support_tickets ADD COLUMN modules_json TEXT NOT NULL DEFAULT '[]';

CREATE TABLE IF NOT EXISTS customer_support_profiles (
  bale_chat_id TEXT PRIMARY KEY,
  bale_user_id TEXT NOT NULL,
  company_name TEXT NOT NULL DEFAULT '',
  application_user_name TEXT NOT NULL DEFAULT '',
  application_username TEXT NOT NULL DEFAULT '',
  software_version TEXT NOT NULL DEFAULT '',
  license_type TEXT NOT NULL DEFAULT '',
  license_status TEXT NOT NULL DEFAULT '',
  license_expiry TEXT NOT NULL DEFAULT '',
  modules_json TEXT NOT NULL DEFAULT '[]',
  source_schema TEXT NOT NULL,
  consented_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_customer_support_profiles_expiry
  ON customer_support_profiles(expires_at);

CREATE TABLE IF NOT EXISTS pending_support_contexts (
  code_hash TEXT PRIMARY KEY,
  payload_json TEXT NOT NULL,
  requester_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  consumed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_pending_support_contexts_requester_created
  ON pending_support_contexts(requester_hash, created_at);
CREATE INDEX IF NOT EXISTS idx_pending_support_contexts_expiry
  ON pending_support_contexts(expires_at);
