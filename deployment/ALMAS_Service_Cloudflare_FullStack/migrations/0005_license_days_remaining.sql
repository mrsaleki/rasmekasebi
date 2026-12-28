-- Add the display-only remaining-days field to support metadata.
-- Apply once after migrations 0002-0004. For a new D1 database, use schema.sql.
ALTER TABLE support_tickets ADD COLUMN license_days_remaining TEXT NOT NULL DEFAULT '';
ALTER TABLE customer_support_profiles ADD COLUMN license_days_remaining TEXT NOT NULL DEFAULT '';
