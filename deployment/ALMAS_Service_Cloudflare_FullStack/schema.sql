-- ALMAS Service D1 schema. Safe to execute more than once.
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS support_tickets (
  ticket_code TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  latest_message_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','answered','closed')),
  bale_chat_id TEXT NOT NULL,
  bale_user_id TEXT NOT NULL,
  bale_username TEXT NOT NULL DEFAULT '',
  bale_first_name TEXT NOT NULL DEFAULT '',
  customer_name TEXT,
  company_name TEXT,
  application_user_name TEXT,
  application_username TEXT,
  software_version TEXT,
  license_type TEXT,
  license_status TEXT,
  license_expiry TEXT,
  license_days_remaining TEXT NOT NULL DEFAULT '',
  modules_json TEXT NOT NULL DEFAULT '[]',
  metadata_note TEXT,
  topic TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tickets_chat_created ON support_tickets(bale_chat_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_status_updated ON support_tickets(status, updated_at DESC);
CREATE TABLE IF NOT EXISTS ticket_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_code TEXT NOT NULL,
  sender_type TEXT NOT NULL CHECK (sender_type IN ('customer','staff','system')),
  sender_id TEXT NOT NULL,
  message_text TEXT NOT NULL DEFAULT '',
  attachment_type TEXT,
  attachment_name TEXT,
  created_at TEXT NOT NULL,
  FOREIGN KEY(ticket_code) REFERENCES support_tickets(ticket_code) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_ticket_messages_ticket ON ticket_messages(ticket_code, id DESC);
CREATE TABLE IF NOT EXISTS user_sessions (
  chat_id TEXT PRIMARY KEY,
  state TEXT NOT NULL DEFAULT 'menu',
  data_json TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS processed_updates (
  update_id TEXT PRIMARY KEY,
  status TEXT NOT NULL DEFAULT 'done' CHECK(status IN ('processing','done')),
  created_at TEXT NOT NULL
);

-- Approved and expiring desktop metadata profile, paired to a Bale private chat.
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
  license_days_remaining TEXT NOT NULL DEFAULT '',
  modules_json TEXT NOT NULL DEFAULT '[]',
  source_schema TEXT NOT NULL,
  consented_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_customer_support_profiles_expiry
  ON customer_support_profiles(expires_at);

-- One-time Bale deep-link pairings. Only SHA-256(code) is stored; raw code is returned once.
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

-- Central Safir OTP challenges. OTPs and phone numbers are never persisted in plaintext.
CREATE TABLE IF NOT EXISTS otp_challenges (
  challenge_key TEXT PRIMARY KEY,
  request_id TEXT NOT NULL,
  phone_hash TEXT NOT NULL,
  license_hash TEXT NOT NULL,
  organization_id TEXT NOT NULL,
  device_id TEXT NOT NULL,
  code_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  verified_at TEXT,
  status TEXT NOT NULL CHECK (status IN ('sent','verified','locked')),
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  invite_count INTEGER NOT NULL DEFAULT 0 CHECK (invite_count >= 0),
  last_invite_at TEXT,
  message_id TEXT NOT NULL DEFAULT '',
  ip_hash TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_otp_phone_created ON otp_challenges(phone_hash, created_at);
CREATE INDEX IF NOT EXISTS idx_otp_license_created ON otp_challenges(license_hash, created_at);
CREATE INDEX IF NOT EXISTS idx_otp_ip_created ON otp_challenges(ip_hash, created_at);
CREATE INDEX IF NOT EXISTS idx_otp_expiry ON otp_challenges(expires_at);
