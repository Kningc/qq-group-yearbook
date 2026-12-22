-- 0002_streaming_variants_and_isolation.sql
-- Adds scalar variant metadata for O(1)-RAM SQLite aggregation/streaming,
-- per-import member profiles for strict single-import isolation & delete rollback,
-- deduplicated @ targets table, and multi-path MD5 local_assets.

ALTER TABLE message_variants ADD COLUMN member_key TEXT NOT NULL DEFAULT '';
ALTER TABLE message_variants ADD COLUMN ts_ms INTEGER NOT NULL DEFAULT 0;
ALTER TABLE message_variants ADD COLUMN seq_num INTEGER;

CREATE TABLE IF NOT EXISTS message_at_targets (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    msg_id TEXT NOT NULL,
    variant_hash TEXT NOT NULL,
    target_member_key TEXT NOT NULL,
    PRIMARY KEY(group_id, msg_id, variant_hash, target_member_key)
);

CREATE INDEX IF NOT EXISTS idx_message_at_targets_lookup
    ON message_at_targets(group_id, msg_id, variant_hash);

-- Per-import member attribute snapshot (cascades cleanly on DELETE import).
-- Strictly zero `remark` column.
CREATE TABLE IF NOT EXISTS member_import_profiles (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    member_key TEXT NOT NULL,
    import_id TEXT NOT NULL REFERENCES imports(import_id) ON DELETE CASCADE,
    uid TEXT,
    uin TEXT,
    latest_group_card TEXT,
    latest_nickname TEXT,
    latest_title TEXT,
    is_bot_candidate INTEGER NOT NULL DEFAULT 0,
    bot_signals_json TEXT NOT NULL DEFAULT '[]',
    first_msg_ts_ms INTEGER NOT NULL,
    last_msg_ts_ms INTEGER NOT NULL,
    PRIMARY KEY(group_id, member_key, import_id)
);

CREATE INDEX IF NOT EXISTS idx_member_import_profiles_import
    ON member_import_profiles(group_id, import_id);

-- Rebuild local_assets to support multiple candidate relative_paths per (group_id, md5, import_id).
CREATE TABLE IF NOT EXISTS local_assets_v2 (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    md5 TEXT NOT NULL,
    import_id TEXT NOT NULL REFERENCES imports(import_id) ON DELETE CASCADE,
    relative_path TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    sub_type TEXT,
    declared_size INTEGER,
    width INTEGER,
    height INTEGER,
    PRIMARY KEY(group_id, md5, import_id, relative_path)
);

INSERT OR IGNORE INTO local_assets_v2(
    group_id, md5, import_id, relative_path, asset_type, sub_type, declared_size, width, height
)
SELECT group_id, md5, import_id, relative_path, asset_type, sub_type, declared_size, width, height
FROM local_assets;

DROP TABLE local_assets;
ALTER TABLE local_assets_v2 RENAME TO local_assets;

CREATE INDEX IF NOT EXISTS idx_local_assets_md5
    ON local_assets(group_id, md5);
