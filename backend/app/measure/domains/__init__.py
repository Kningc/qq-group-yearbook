"""Declarative metric domain plugins (imported once to populate DEFAULT_REGISTRY)."""

from __future__ import annotations

from app.measure.domains import (
    emote,
    group_qa,
    life_trajectory,
    media,
    meme_repeat,
    msg_rec,
    person_play,
    play_behavior,
    social_network,
    social_rel,
    time_life,
    word_topic,
)

__all__ = [
    "emote",
    "group_qa",
    "life_trajectory",
    "media",
    "meme_repeat",
    "msg_rec",
    "person_play",
    "play_behavior",
    "social_network",
    "social_rel",
    "time_life",
    "word_topic",
]
