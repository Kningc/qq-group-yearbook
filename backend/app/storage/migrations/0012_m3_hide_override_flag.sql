-- M3.2: Distinguish explicit hide_in_share changes (including un-hiding) from absence of override.
ALTER TABLE member_privacy_overrides
    ADD COLUMN hide_overridden INTEGER NOT NULL DEFAULT 0;
