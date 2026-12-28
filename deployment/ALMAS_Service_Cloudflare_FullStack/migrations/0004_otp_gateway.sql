-- Server-side Safir OTP gateway. Contains hashes only; never raw OTPs or phone numbers.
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
