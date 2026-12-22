-- 0006_m2_lexicon_and_pins.sql
-- M2.1: Group-scoped lexicon governance rules/history, pinned highlights,
-- and split FTS5 UPDATE triggers so lexicon changes rebuild ONLY messages_fts_tokens.

DROP TRIGGER IF EXISTS trg_search_variant_docs_au;

CREATE TRIGGER IF NOT EXISTS trg_search_variant_docs_au_tokens
AFTER UPDATE OF tokens_text ON search_variant_docs
WHEN old.tokens_text != new.tokens_text
BEGIN
    INSERT INTO messages_fts_tokens(messages_fts_tokens, rowid, tokens_text)
    VALUES ('delete', old.doc_id, old.tokens_text);
    INSERT INTO messages_fts_tokens(rowid, tokens_text)
    VALUES (new.doc_id, new.tokens_text);
END;

CREATE TRIGGER IF NOT EXISTS trg_search_variant_docs_au_trigram
AFTER UPDATE OF clean_text_norm ON search_variant_docs
WHEN old.clean_text_norm != new.clean_text_norm
BEGIN
    INSERT INTO messages_fts_trigram(messages_fts_trigram, rowid, clean_text_norm)
    VALUES ('delete', old.doc_id, old.clean_text_norm);
    INSERT INTO messages_fts_trigram(rowid, clean_text_norm)
    VALUES (new.doc_id, new.clean_text_norm);
END;

CREATE TABLE IF NOT EXISTS lexicon_rules (
    rule_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    rule_type TEXT NOT NULL CHECK(rule_type IN ('merge', 'split', 'alias', 'exclude')),
    source_term TEXT NOT NULL,
    target_json TEXT NOT NULL DEFAULT '{}',
    active INTEGER NOT NULL DEFAULT 1,
    version_added INTEGER NOT NULL DEFAULT 1,
    created_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lexicon_rules_group_active
    ON lexicon_rules(group_id, active, created_at_ms DESC);

CREATE TABLE IF NOT EXISTS lexicon_history (
    history_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    action TEXT NOT NULL CHECK(action IN ('add', 'remove', 'undo')),
    rule_id TEXT NOT NULL,
    rule_type TEXT NOT NULL CHECK(rule_type IN ('merge', 'split', 'alias', 'exclude')),
    source_term TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT,
    undone INTEGER NOT NULL DEFAULT 0,
    lexicon_version INTEGER NOT NULL,
    created_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lexicon_history_group
    ON lexicon_history(group_id, created_at_ms DESC);

CREATE TABLE IF NOT EXISTS pinned_highlights (
    pin_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    source_type TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    start_ts_ms INTEGER NOT NULL,
    end_ts_ms INTEGER NOT NULL,
    anchor_msg_id TEXT,
    msg_ids_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pinned_highlights_dataset
    ON pinned_highlights(dataset_id, created_at_ms DESC);
