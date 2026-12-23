-- 0016_recap_personal_config.sql
-- Switches of the personal chapters and the content chosen for each member's page.
ALTER TABLE recap_plans ADD COLUMN personal_json TEXT NOT NULL DEFAULT '{}';
