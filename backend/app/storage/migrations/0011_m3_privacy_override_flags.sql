-- M3.1: Distinguish explicit custom_display_name clearing from absence of override.
ALTER TABLE member_privacy_overrides
    ADD COLUMN custom_name_overridden INTEGER NOT NULL DEFAULT 0;
