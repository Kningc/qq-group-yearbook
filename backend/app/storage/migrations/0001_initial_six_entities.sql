-- 0001_initial_six_entities.sql
-- Six core entities + message_variants + privacy-hardened members (NO remark column) + jobs

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS groups (
    group_id TEXT PRIMARY KEY,
    peer_uid TEXT NOT NULL UNIQUE,
    group_name TEXT NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    lexicon_version INTEGER NOT NULL DEFAULT 1,
    bot_roster_version INTEGER NOT NULL DEFAULT 1,
    identity_version INTEGER NOT NULL DEFAULT 1,
    created_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS imports (
    import_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    source_type TEXT NOT NULL,
    source_label TEXT NOT NULL,
    export_time_ms INTEGER,
    export_time_source TEXT NOT NULL,
    export_time_confidence TEXT NOT NULL,
    manifest_hash TEXT NOT NULL,
    resource_root TEXT,
    input_record_count INTEGER NOT NULL DEFAULT 0,
    parsed_record_count INTEGER NOT NULL DEFAULT 0,
    duplicate_record_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('staging', 'committed', 'failed')),
    diagnostics_json TEXT NOT NULL DEFAULT '{}',
    imported_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_imports_group_status
    ON imports(group_id, status, imported_at_ms);

CREATE TABLE IF NOT EXISTS messages (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    msg_id TEXT NOT NULL,
    active_variant_hash TEXT NOT NULL,
    seq_raw TEXT NOT NULL,
    seq_num INTEGER,
    source_order INTEGER NOT NULL DEFAULT 0,
    ts_ms INTEGER NOT NULL,
    member_key TEXT NOT NULL,
    raw_type TEXT NOT NULL,
    is_system INTEGER NOT NULL,
    is_recalled INTEGER NOT NULL,
    is_valid INTEGER NOT NULL,
    has_text_elem INTEGER NOT NULL,
    has_markdown_elem INTEGER NOT NULL,
    has_analyzable_text INTEGER NOT NULL,
    clean_text TEXT NOT NULL,
    char_count INTEGER NOT NULL,
    reply_to_msg_id TEXT,
    PRIMARY KEY(group_id, msg_id)
);

CREATE INDEX IF NOT EXISTS idx_messages_ts_seq
    ON messages(group_id, ts_ms, seq_num, source_order);
CREATE INDEX IF NOT EXISTS idx_messages_member_ts
    ON messages(group_id, member_key, ts_ms);
CREATE INDEX IF NOT EXISTS idx_messages_reply
    ON messages(group_id, reply_to_msg_id);

CREATE TABLE IF NOT EXISTS message_variants (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    msg_id TEXT NOT NULL,
    variant_hash TEXT NOT NULL,
    normalized_payload_zstd BLOB NOT NULL,
    is_recalled INTEGER NOT NULL,
    is_system INTEGER NOT NULL,
    is_valid INTEGER NOT NULL,
    has_text_elem INTEGER NOT NULL,
    has_markdown_elem INTEGER NOT NULL,
    has_analyzable_text INTEGER NOT NULL,
    reply_to_msg_id TEXT,
    first_import_id TEXT NOT NULL,
    PRIMARY KEY(group_id, msg_id, variant_hash)
);

CREATE TABLE IF NOT EXISTS message_sources (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    msg_id TEXT NOT NULL,
    import_id TEXT NOT NULL REFERENCES imports(import_id) ON DELETE CASCADE,
    variant_hash TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    line_no INTEGER NOT NULL,
    source_order INTEGER NOT NULL DEFAULT 0,
    conflict_flag INTEGER NOT NULL DEFAULT 0,
    conflict_detail_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(group_id, msg_id, import_id)
);

CREATE INDEX IF NOT EXISTS idx_message_sources_import
    ON message_sources(import_id, group_id, msg_id);
CREATE INDEX IF NOT EXISTS idx_message_sources_variant
    ON message_sources(group_id, msg_id, variant_hash);

CREATE TABLE IF NOT EXISTS message_elements (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    msg_id TEXT NOT NULL,
    variant_hash TEXT NOT NULL,
    elem_index INTEGER NOT NULL,
    elem_type TEXT NOT NULL,
    md5 TEXT,
    sub_type TEXT,
    size INTEGER,
    duration INTEGER,
    target_uid TEXT,
    referenced_msg_id TEXT,
    face_id TEXT,
    emoji_id TEXT,
    bot_appid TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(group_id, msg_id, variant_hash, elem_index)
);

CREATE INDEX IF NOT EXISTS idx_message_elements_type_md5
    ON message_elements(group_id, elem_type, md5);

CREATE TABLE IF NOT EXISTS interactions (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    msg_id TEXT NOT NULL,
    variant_hash TEXT NOT NULL,
    from_member TEXT NOT NULL,
    to_member TEXT NOT NULL,
    via_at INTEGER NOT NULL,
    via_reply INTEGER NOT NULL,
    is_self INTEGER NOT NULL,
    is_all INTEGER NOT NULL,
    latency_ms INTEGER,
    ref_msg_id TEXT,
    PRIMARY KEY(group_id, msg_id, variant_hash, to_member)
);

CREATE INDEX IF NOT EXISTS idx_interactions_from_to
    ON interactions(group_id, from_member, to_member);

CREATE TABLE IF NOT EXISTS datasets (
    dataset_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    import_ids_json TEXT NOT NULL,
    start_ts_ms INTEGER,
    end_ts_ms INTEGER,
    filter_preset_json TEXT NOT NULL DEFAULT '{}',
    created_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('editing', 'frozen')),
    version_pins_json TEXT NOT NULL,
    payload_zstd BLOB NOT NULL,
    created_at_ms INTEGER NOT NULL
);

-- Privacy invariant: NO `remark` column exists in `members`.
CREATE TABLE IF NOT EXISTS members (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    member_key TEXT NOT NULL,
    uid TEXT,
    uin TEXT,
    latest_group_card TEXT,
    latest_nickname TEXT,
    latest_title TEXT,
    custom_display_name TEXT,
    is_bot_candidate INTEGER NOT NULL DEFAULT 0,
    bot_signals_json TEXT NOT NULL DEFAULT '[]',
    is_bot_confirmed INTEGER NOT NULL DEFAULT 0,
    hide_in_share INTEGER NOT NULL DEFAULT 0,
    member_seq INTEGER NOT NULL,
    PRIMARY KEY(group_id, member_key)
);

CREATE TABLE IF NOT EXISTS member_observations (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    member_key TEXT NOT NULL,
    import_id TEXT NOT NULL REFERENCES imports(import_id) ON DELETE CASCADE,
    field_type TEXT NOT NULL,
    value TEXT NOT NULL,
    observed_at_ms INTEGER,
    observed_time_source TEXT NOT NULL,
    observed_time_confidence TEXT NOT NULL,
    first_msg_ts_ms INTEGER NOT NULL,
    last_msg_ts_ms INTEGER NOT NULL,
    PRIMARY KEY(group_id, member_key, import_id, field_type, value)
);

CREATE TABLE IF NOT EXISTS local_assets (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    md5 TEXT NOT NULL,
    import_id TEXT NOT NULL REFERENCES imports(import_id) ON DELETE CASCADE,
    asset_type TEXT NOT NULL,
    sub_type TEXT,
    relative_path TEXT NOT NULL,
    declared_size INTEGER,
    width INTEGER,
    height INTEGER,
    PRIMARY KEY(group_id, md5, import_id)
);

CREATE INDEX IF NOT EXISTS idx_local_assets_md5
    ON local_assets(group_id, md5);

CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    target_id TEXT,
    status TEXT NOT NULL CHECK(
        status IN ('PENDING', 'RUNNING', 'PAUSED', 'SUCCEEDED', 'FAILED', 'CANCELLED')
    ),
    progress REAL NOT NULL DEFAULT 0.0,
    checkpoint_json TEXT NOT NULL DEFAULT '{}',
    error_detail TEXT,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL
);
