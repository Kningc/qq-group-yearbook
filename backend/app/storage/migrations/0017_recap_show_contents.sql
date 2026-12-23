-- 0017_recap_show_contents.sql
-- Whether the group report starts with a table of contents.
ALTER TABLE recap_plans ADD COLUMN show_contents INTEGER NOT NULL DEFAULT 1;
