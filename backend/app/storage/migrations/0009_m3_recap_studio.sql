-- 0009_m3_recap_studio.sql
-- M3: Recap Studio plans, frozen snapshots surviving source import deletion, and 9-pin provenance.

DROP TABLE IF EXISTS analysis_snapshots;

CREATE TABLE IF NOT EXISTS analysis_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    dataset_id TEXT REFERENCES datasets(dataset_id) ON DELETE SET NULL,
    status TEXT NOT NULL CHECK(status IN ('editing', 'frozen')),
    version_pins_json TEXT NOT NULL,
    payload_zstd BLOB NOT NULL,
    source_imports_removed INTEGER NOT NULL DEFAULT 0,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_group_status
    ON analysis_snapshots(group_id, status, created_at_ms DESC);

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_dataset
    ON analysis_snapshots(dataset_id, status);

CREATE TABLE IF NOT EXISTS recap_plans (
    plan_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    dataset_id TEXT REFERENCES datasets(dataset_id) ON DELETE SET NULL,
    snapshot_id TEXT REFERENCES analysis_snapshots(snapshot_id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    epilogue TEXT NOT NULL DEFAULT '',
    period_mode TEXT NOT NULL DEFAULT 'stage',
    theme_id TEXT NOT NULL DEFAULT 'yearbook',
    status TEXT NOT NULL CHECK(status IN ('editing', 'frozen')) DEFAULT 'editing',
    modules_json TEXT NOT NULL DEFAULT '[]',
    pinned_ids_json TEXT NOT NULL DEFAULT '[]',
    privacy_options_json TEXT NOT NULL DEFAULT '{}',
    version_pins_json TEXT NOT NULL DEFAULT '{}',
    source_imports_removed INTEGER NOT NULL DEFAULT 0,
    plan_version INTEGER NOT NULL DEFAULT 1,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL,
    frozen_at_ms INTEGER
);

CREATE INDEX IF NOT EXISTS idx_recap_plans_group_updated
    ON recap_plans(group_id, updated_at_ms DESC);

CREATE INDEX IF NOT EXISTS idx_recap_plans_dataset_updated
    ON recap_plans(dataset_id, updated_at_ms DESC);
