-- 0013_m4_history_and_export_time.sql
-- M4 (ADR-004): per-import observed group name + original export-time provenance so a
-- user-confirmed export time can be audited and reverted, and deleting an import restores
-- the surviving group name.

ALTER TABLE imports ADD COLUMN observed_group_name TEXT;
ALTER TABLE imports ADD COLUMN original_export_time_ms INTEGER;
ALTER TABLE imports ADD COLUMN original_export_time_source TEXT;
ALTER TABLE imports ADD COLUMN original_export_time_confidence TEXT;
ALTER TABLE imports ADD COLUMN export_time_confirmed_at_ms INTEGER;

UPDATE imports
SET observed_group_name = (
    SELECT g.group_name FROM groups g WHERE g.group_id = imports.group_id
)
WHERE observed_group_name IS NULL;

CREATE INDEX IF NOT EXISTS idx_member_observations_import
    ON member_observations(import_id);
