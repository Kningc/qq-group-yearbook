-- 0014_m4_pin_scope_evidence.sql
-- M4 (ADR-004 §2.5): a pin remembers which imports its dataset selected when the pin was made.
-- The value stays only while that selection has never changed, so a non-NULL value proves that
-- every excerpt made from the pin came from these imports. Existing pins have no such proof.

ALTER TABLE pinned_highlights ADD COLUMN scope_import_ids_json TEXT;

-- A trigger, not repository code, so that no present or future writer can skip it.
CREATE TRIGGER IF NOT EXISTS trg_datasets_imports_changed
AFTER UPDATE OF import_ids_json ON datasets
WHEN OLD.import_ids_json IS NOT NEW.import_ids_json
BEGIN
    UPDATE pinned_highlights SET scope_import_ids_json = NULL
    WHERE dataset_id = NEW.dataset_id;
END;
