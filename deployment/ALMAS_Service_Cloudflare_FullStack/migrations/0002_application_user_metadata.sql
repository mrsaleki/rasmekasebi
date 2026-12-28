-- Apply only to an existing D1 database initialized with the earlier schema.sql.
-- For a brand-new database, the current schema.sql already contains these columns.
ALTER TABLE support_tickets ADD COLUMN application_user_name TEXT;
ALTER TABLE support_tickets ADD COLUMN application_username TEXT;
