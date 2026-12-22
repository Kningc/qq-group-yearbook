-- 0004_fts_search_and_cache.sql
-- Per-variant three-tier Chinese & Emoji FTS5 search tables + Zstd derived metric cache.

CREATE TABLE IF NOT EXISTS search_variant_docs (
    doc_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    msg_id TEXT NOT NULL,
    variant_hash TEXT NOT NULL,
    clean_text TEXT NOT NULL,
    clean_text_norm TEXT NOT NULL,
    tokens_text TEXT NOT NULL,
    UNIQUE(group_id, msg_id, variant_hash)
);

CREATE INDEX IF NOT EXISTS idx_search_variant_docs_lookup
    ON search_variant_docs(group_id, msg_id, variant_hash);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts_tokens USING fts5(
    tokens_text,
    content='search_variant_docs',
    content_rowid='doc_id',
    tokenize='unicode61'
);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts_trigram USING fts5(
    clean_text_norm,
    content='search_variant_docs',
    content_rowid='doc_id',
    tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS trg_search_variant_docs_ai
AFTER INSERT ON search_variant_docs
BEGIN
    INSERT INTO messages_fts_tokens(rowid, tokens_text)
    VALUES (new.doc_id, new.tokens_text);
    INSERT INTO messages_fts_trigram(rowid, clean_text_norm)
    VALUES (new.doc_id, new.clean_text_norm);
END;

CREATE TRIGGER IF NOT EXISTS trg_search_variant_docs_ad
AFTER DELETE ON search_variant_docs
BEGIN
    INSERT INTO messages_fts_tokens(messages_fts_tokens, rowid, tokens_text)
    VALUES ('delete', old.doc_id, old.tokens_text);
    INSERT INTO messages_fts_trigram(messages_fts_trigram, rowid, clean_text_norm)
    VALUES ('delete', old.doc_id, old.clean_text_norm);
END;

CREATE TRIGGER IF NOT EXISTS trg_search_variant_docs_au
AFTER UPDATE ON search_variant_docs
BEGIN
    INSERT INTO messages_fts_tokens(messages_fts_tokens, rowid, tokens_text)
    VALUES ('delete', old.doc_id, old.tokens_text);
    INSERT INTO messages_fts_trigram(messages_fts_trigram, rowid, clean_text_norm)
    VALUES ('delete', old.doc_id, old.clean_text_norm);
    INSERT INTO messages_fts_tokens(rowid, tokens_text)
    VALUES (new.doc_id, new.tokens_text);
    INSERT INTO messages_fts_trigram(rowid, clean_text_norm)
    VALUES (new.doc_id, new.clean_text_norm);
END;

CREATE TABLE IF NOT EXISTS metric_cache (
    cache_key TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    metric_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    depends_on_bot_roster INTEGER NOT NULL,
    layer TEXT NOT NULL,
    dataset_scope_hash TEXT NOT NULL,
    algorithm_version TEXT NOT NULL,
    lexicon_version INTEGER NOT NULL,
    bot_roster_version INTEGER NOT NULL,
    timezone TEXT NOT NULL,
    filter_hash TEXT NOT NULL,
    payload_zstd BLOB NOT NULL,
    created_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_metric_cache_group_scope
    ON metric_cache(group_id, scope, depends_on_bot_roster);
CREATE INDEX IF NOT EXISTS idx_metric_cache_dataset
    ON metric_cache(dataset_id, layer);
