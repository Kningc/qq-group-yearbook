-- 0007_m2_3_event_overrides.sql
-- Persisted user overrides for M2.3 Event Replay (rename / split / merge / exclude_relay).

CREATE TABLE IF NOT EXISTS event_overrides (
    override_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    action TEXT NOT NULL CHECK(action IN ('rename', 'split', 'merge', 'exclude_relay')),
    target_key TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_event_overrides_dataset
    ON event_overrides(dataset_id, created_at_ms ASC);
