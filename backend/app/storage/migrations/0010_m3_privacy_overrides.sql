-- 0010_m3_privacy_overrides.sql
-- Persist group-scoped member privacy overrides (hide_in_share / custom_display_name / known names)
-- so deleting a source import NEVER un-hides a member in surviving frozen reports.

CREATE TABLE IF NOT EXISTS member_privacy_overrides (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    member_key TEXT NOT NULL,
    hide_in_share INTEGER NOT NULL DEFAULT 0,
    custom_display_name TEXT,
    known_names_json TEXT NOT NULL DEFAULT '[]',
    known_accounts_json TEXT NOT NULL DEFAULT '[]',
    member_seq INTEGER NOT NULL DEFAULT 1,
    updated_at_ms INTEGER NOT NULL,
    PRIMARY KEY(group_id, member_key)
);

-- Backfill any existing member privacy settings already in `members`
INSERT OR IGNORE INTO member_privacy_overrides(
    group_id, member_key, hide_in_share, custom_display_name,
    known_names_json, known_accounts_json, member_seq, updated_at_ms
)
SELECT
    group_id,
    member_key,
    hide_in_share,
    custom_display_name,
    '[]',
    '[]',
    member_seq,
    0
FROM members
WHERE hide_in_share = 1 OR custom_display_name IS NOT NULL;
