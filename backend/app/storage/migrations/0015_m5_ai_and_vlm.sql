-- 0015_m5_ai_and_vlm.sql
-- M5 (ADR-005): optional AI layer. Nothing here is read by any metric. API keys are NOT stored in
-- SQLite; `ai_configs` only holds the endpoint and limits.

CREATE TABLE IF NOT EXISTS ai_settings (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    settings_json TEXT NOT NULL,
    updated_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_configs (
    slot TEXT PRIMARY KEY CHECK(slot IN ('microcopy', 'map', 'reduce', 'ondemand', 'vlm')),
    config_json TEXT NOT NULL,
    updated_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_runs (
    job_id TEXT PRIMARY KEY REFERENCES jobs(job_id) ON DELETE CASCADE,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    mode TEXT NOT NULL,
    spent_tokens INTEGER NOT NULL DEFAULT 0,
    artifact_id TEXT,
    run_zstd BLOB NOT NULL,
    created_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_runs_dataset ON ai_runs(dataset_id, created_at_ms DESC);

CREATE TABLE IF NOT EXISTS ai_previews (
    batch_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES ai_runs(job_id) ON DELETE CASCADE,
    preview_hash TEXT NOT NULL,
    image_hash TEXT,
    confirm_mode TEXT NOT NULL CHECK(confirm_mode IN ('strict', 'preauthorized')),
    confirmed INTEGER NOT NULL DEFAULT 0,
    request_zstd BLOB NOT NULL,
    created_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_previews_job ON ai_previews(job_id);

CREATE TABLE IF NOT EXISTS ai_job_batches (
    batch_id TEXT PRIMARY KEY REFERENCES ai_previews(batch_id) ON DELETE CASCADE,
    job_id TEXT NOT NULL REFERENCES ai_runs(job_id) ON DELETE CASCADE,
    phase TEXT NOT NULL,
    seq INTEGER NOT NULL,
    label TEXT NOT NULL,
    status TEXT NOT NULL CHECK(
        status IN ('awaiting', 'running', 'succeeded', 'failed', 'skipped_budget')
    ),
    est_input_tokens INTEGER NOT NULL,
    max_output_tokens INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    used_tokens INTEGER NOT NULL DEFAULT 0,
    coverage_json TEXT NOT NULL DEFAULT '{}',
    result_zstd BLOB,
    error_code TEXT,
    updated_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_job_batches_job ON ai_job_batches(job_id, phase, seq);

CREATE TABLE IF NOT EXISTS ai_artifacts (
    artifact_id TEXT PRIMARY KEY,
    lineage_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    mode TEXT NOT NULL,
    import_ids_json TEXT NOT NULL,
    vlm_cache_version INTEGER,
    requires_human_review INTEGER NOT NULL DEFAULT 0,
    artifact_zstd BLOB NOT NULL,
    created_at_ms INTEGER NOT NULL,
    UNIQUE(lineage_id, version)
);

CREATE INDEX IF NOT EXISTS idx_ai_artifacts_dataset
    ON ai_artifacts(dataset_id, created_at_ms DESC);

-- Read-only captions for the AI layer; no metric query may join this table.
CREATE TABLE IF NOT EXISTS vlm_captions (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    md5 TEXT NOT NULL,
    model_id TEXT NOT NULL,
    caption TEXT NOT NULL,
    meme_tag TEXT NOT NULL DEFAULT '',
    asset_hash TEXT NOT NULL,
    task_version TEXT NOT NULL,
    created_at_ms INTEGER NOT NULL,
    PRIMARY KEY(group_id, md5, model_id)
);

CREATE TABLE IF NOT EXISTS vlm_cache_state (
    group_id TEXT PRIMARY KEY REFERENCES groups(group_id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 0
);

ALTER TABLE recap_plans ADD COLUMN ai_content_json TEXT NOT NULL DEFAULT '{}';
