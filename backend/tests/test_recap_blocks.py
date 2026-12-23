"""Switches and choices inside report chapters, from the plan down to posters and pictures."""

from __future__ import annotations

from typing import Any

import pytest
from app.domain.entities import MemberProfile
from app.domain.enums import SnapshotStatus
from app.domain.ids import GroupId, MemberKey, PlanId, SnapshotId
from app.domain.recap_models import (
    RecapAiContent,
    RecapBlockConfig,
    RecapModuleConfig,
    RecapPersonalCard,
    RecapPersonalConfig,
    RecapPlan,
    RecapVersionPins,
    StoredSnapshotRecord,
)
from app.recap.blocks import GROUP_BLOCKS, PERSONAL_BLOCKS
from app.recap.choices import group_choices, personal_choices, removed_content_flags
from app.recap.pools import personal_page_members, personal_partners, repeat_chains
from app.recap.privacy_guard import LivePrivacyContext, build_live_privacy_context
from app.recap.redactor import ShareRedactorImpl
from app.recap.wording import MODULE_COPY

GROUP = GroupId("g1")
MEMBERS = [f"uid:u_{i}" for i in range(10)]


def _md5(number: int) -> str:
    return f"{number:032x}"


def _payload() -> dict[str, Any]:
    """Ten members with eight stickers of their own each, and twenty popular in the group."""
    data: dict[str, Any] = {
        "group.overview": {"funnel": {"valid_message_count": 900}, "speaker_count": 10},
        "person.profiles": {
            "profiles": [
                {"member_key": mk, "valid_message_count": 100 - i, "rank": i + 1, "active_days": 5}
                for i, mk in enumerate(MEMBERS)
            ]
        },
        "time.rhythm": {"hourly": [1] * 24, "heatmap_24x7": [[1] * 24] * 7, "peak_hour": 21},
        "word.overview": {
            "cloud": [
                {"term": f"词{i:02d}", "doc_freq": 90 - i, "unique_users": 3} for i in range(60)
            ]
        },
        "topic.trends": {
            "weekly": {"rising": [{"term": "周词", "delta_rate": 1.0}]},
            "monthly": {"rising": [{"term": "月词", "delta_rate": 2.0, "curr_doc_freq": 7}]},
        },
        "meme.overview": {
            "hot": [{"text": f"梗{i}", "count": 50 - i, "unique_users": 4} for i in range(20)],
            "repeat": {
                "chain_count": 2,
                "top_chains": [
                    {"text": "哈哈", "length": 9, "unique_users": 5, "start_ts_ms": 1},
                    {"text": "好耶", "length": 7, "unique_users": 4, "start_ts_ms": 2},
                ],
            },
        },
        "emote.overview": {
            "total_emote_count": 500,
            "pack": {"top_stickers": [{"md5": _md5(i), "count": 60 - i} for i in range(20)]},
            "emoji": {"top_emojis": [{"cluster": "😂", "count": 9}, {"cluster": "👍", "count": 5}]},
        },
        "social.interactions": {
            "partition": {"human_only": 30},
            "top_mutual_pairs": [
                {
                    "member_a": MEMBERS[0],
                    "member_b": MEMBERS[1],
                    "total": 9,
                    "a_to_b": 5,
                    "b_to_a": 4,
                }
            ],
        },
        "social.network": {
            "layers": {
                "merged": [
                    {"source": MEMBERS[8], "target": MEMBERS[9], "weight": 3},
                    {"source": MEMBERS[9], "target": MEMBERS[8], "weight": 1},
                    {"source": MEMBERS[8], "target": MEMBERS[0], "weight": 2},
                    {"source": MEMBERS[8], "target": MEMBERS[1], "weight": 40},
                ]
            }
        },
        "word.habit": {
            "members": [
                {
                    "member_key": MEMBERS[2],
                    "terms": [{"term": f"口头禅{i}", "member_tf": 30 - i} for i in range(15)],
                }
            ]
        },
    }
    return {
        "metrics": {mid: {"availability": "OK", "data": d} for mid, d in data.items()},
        "composite": {
            "events": {
                "items": [
                    {"event_id": f"e{i}", "title": f"热议事件：事{i}", "message_count": 50 - i}
                    for i in range(8)
                ]
            }
        },
        "personal_raw": {
            mk: {
                "top_stickers": [{"md5": _md5(1000 + who * 100 + i), "count": 9} for i in range(8)]
            }
            for who, mk in enumerate(MEMBERS)
        },
    }


def _members(**flags: dict[str, Any]) -> list[MemberProfile]:
    return [
        MemberProfile(
            group_id=GROUP,
            member_key=MemberKey(mk),
            member_seq=seq,
            **{"latest_nickname": f"成员{seq}", **flags.get(mk.removeprefix("uid:"), {})},
        )
        for seq, mk in enumerate(MEMBERS, start=1)
    ]


def _privacy(*, anonymous: bool = False, **flags: dict[str, Any]) -> LivePrivacyContext:
    return build_live_privacy_context(
        group_id=GROUP,
        snapshot_member_dir={},
        live_members=_members(**flags),
        anonymous_mode=anonymous,
    )


def _plan(
    blocks: dict[str, dict[str, RecapBlockConfig]] | None = None,
    personal: RecapPersonalConfig | None = None,
    **changes: Any,
) -> RecapPlan:
    return RecapPlan(
        plan_id=PlanId("pl"),
        group_id=GROUP,
        title="测试报告",
        modules=tuple(
            RecapModuleConfig(
                id=mid, title=title, subtitle=subtitle, blocks=(blocks or {}).get(mid, {})
            )
            for mid, (title, subtitle) in MODULE_COPY.items()
        ),
        personal=personal or RecapPersonalConfig(),
        version_pins=RecapVersionPins(dataset_scope_hash="h"),
        created_at_ms=1,
        updated_at_ms=1,
        **changes,
    )


def _bundle(plan: RecapPlan, tmp_path: Any = None, **flags: dict[str, Any]) -> Any:
    bundle, _ = ShareRedactorImpl().build_studio_bundle(
        plan=plan,
        snapshot=StoredSnapshotRecord(
            snapshot_id=SnapshotId("s"),
            group_id=GROUP,
            status=SnapshotStatus.EDITING,
            version_pins=plan.version_pins,
            payload=_payload(),
            created_at_ms=1,
            updated_at_ms=1,
        ),
        live_members=_members(**flags),
        asset_resolver=(lambda md5: str(tmp_path / "s.png")) if tmp_path else None,
    )
    return bundle


def _card(bundle: Any, card_id: str) -> dict[str, Any]:
    return next(c for c in bundle.cards if c["id"] == card_id)


def _labels(rows: list[dict[str, Any]]) -> list[str]:
    return [r["label"] for r in rows]


def test_every_chapter_declares_its_parts() -> None:
    assert set(GROUP_BLOCKS) == set(MODULE_COPY)
    for specs in (*GROUP_BLOCKS.values(), *PERSONAL_BLOCKS.values()):
        assert len({s.id for s in specs}) == len(specs)
        assert all(0 < s.shown <= s.pool for s in specs if s.kind != "switch")


def test_defaults_follow_the_ranking() -> None:
    card = _card(_bundle(_plan()), "topics-words")
    assert _labels(card["rankings"]) == [f"词{i:02d}" for i in range(15)]
    assert card["summaryText"].startswith("被提到最多的是「词00」")
    assert card["subtitle"] == MODULE_COPY["topics-words"][1]
    assert card["picked"] == []


def test_rising_words_come_from_months_and_fall_back_to_weeks() -> None:
    assert _labels(_card(_bundle(_plan()), "topics-words")["risingTerms"]) == ["月词"]
    payload = _payload()
    payload["metrics"]["topic.trends"]["data"]["monthly"]["rising"] = []
    cards = group_choices(_plan(), payload, _privacy())
    rising = next(b for c in cards for b in c.blocks if b.spec.id == "rising")
    assert [c.label for c in rising.candidates] == ["周词"]


def test_each_part_can_be_switched_off() -> None:
    off = RecapBlockConfig(enabled=False)
    bundle = _bundle(_plan({"time-rhythm": {"lead": off, "heatmap": off}}))
    card = _card(bundle, "time-rhythm")
    assert card["summaryText"] == "" and card["heatmap24x7"] == []
    assert len(card["series"]) == 24 and card["kpis"]


def test_a_chapter_without_any_part_disappears() -> None:
    off = {s.id: RecapBlockConfig(enabled=False) for s in GROUP_BLOCKS["time-rhythm"]}
    assert "time-rhythm" not in [c["id"] for c in _bundle(_plan({"time-rhythm": off})).cards]


def test_choosing_words_changes_the_list_the_text_and_the_poster() -> None:
    picks = RecapBlockConfig(picks=("词30", "词05", "没有这个词"))
    bundle = _bundle(_plan({"topics-words": {"words": picks}}))
    card = _card(bundle, "topics-words")
    assert [(r["rank"], r["label"]) for r in card["rankings"]] == [(1, "词05"), (2, "词30")]
    assert card["summaryText"] == "群里常提到「词05」和「词30」。"
    assert card["subtitle"] != MODULE_COPY["topics-words"][1]
    assert card["picked"] == ["words"]
    assert bundle.poster_summary["topWords"] == ["词05", "词30"]


def test_the_top_word_is_still_called_the_top_while_it_is_kept() -> None:
    picks = RecapBlockConfig(picks=("词00", "词30"))
    card = _card(_bundle(_plan({"topics-words": {"words": picks}})), "topics-words")
    assert card["summaryText"].startswith("被提到最多的是「词00」")


def test_choosing_nothing_hides_the_part_and_its_sentence() -> None:
    none = RecapBlockConfig(picks=())
    card = _card(_bundle(_plan({"topics-words": {"words": none}})), "topics-words")
    assert card["rankings"] == [] and card["summaryText"] == ""
    assert card["risingTerms"]


def test_choices_never_exceed_the_limit_and_rankings_keep_their_order() -> None:
    many = RecapBlockConfig(picks=tuple(f"梗{i}" for i in range(20)))
    people = RecapBlockConfig(limit=3, picks=(MEMBERS[5],))
    plan = _plan({"memes-repeats": {"phrases": many}, "group-overview": {"speakers": people}})
    bundle = _bundle(plan)
    assert len(_card(bundle, "memes-repeats")["rankings"]) == 10
    speakers = _labels(_card(bundle, "group-overview")["rankings"])
    assert speakers == ["成员1", "成员2", "成员3"]


def test_posters_leave_out_chapters_that_are_off() -> None:
    plan = _plan()
    modules = tuple(
        m.model_copy(update={"enabled": m.id not in ("emotes-stickers", "social-network")})
        for m in plan.modules
    )
    summary = _bundle(plan.model_copy(update={"modules": modules})).poster_summary
    assert summary["topStickers"] == [] and summary["topPairs"] == []
    assert summary["topSpeakers"] and summary["topWords"]


def test_moments_can_be_chosen_by_event() -> None:
    picks = RecapBlockConfig(picks=("e7", "e1"))
    card = _card(_bundle(_plan({"events-highlights": {"moments": picks}})), "events-highlights")
    assert [h["title"] for h in card["highlights"]] == ["聊起事1", "聊起事7"]
    assert card["summaryText"] == "2 次特别热闹的聊天。"


def test_personal_switches_apply_to_everyone_but_choices_only_to_one() -> None:
    config = RecapPersonalConfig(
        cards={
            "personal-rhythm": RecapPersonalCard(enabled=False),
            "personal-overview": RecapPersonalCard(
                blocks={"numbers": RecapBlockConfig(enabled=False)}
            ),
        },
        picks={
            MEMBERS[2]: {
                "personal-vocab/words": ("口头禅3",),
                "personal-emotes/stickers": (_md5(1207),),
            }
        },
    )
    people = {p["displayName"]: p for p in _bundle(_plan(personal=config)).personal_bundles}
    for person in people.values():
        cards = {c["id"]: c for c in person["cards"]}
        assert "personal-rhythm" not in cards
        assert cards["personal-overview"]["kpis"] == []
    cards = {c["id"]: c for c in people["成员3"]["cards"]}
    assert _labels(cards["personal-vocab"]["rankings"]) == ["口头禅3"]
    assert cards["personal-vocab"]["summaryText"] == "常说「口头禅3」。"
    assert people["成员3"]["topWords"] == ["口头禅3"]
    assert [s["md5"] for s in cards["personal-emotes"]["stickers"]] == [_md5(1207)]
    other = {c["id"]: c for c in people["成员4"]["cards"]}
    assert len(other["personal-emotes"]["stickers"]) == 6


def test_exactly_the_pictures_on_show_are_embedded(tmp_path: Any) -> None:
    from PIL import Image

    Image.new("RGB", (8, 8), "red").save(tmp_path / "s.png")
    config = RecapPersonalConfig(picks={MEMBERS[0]: {"personal-emotes/stickers": (_md5(1007),)}})
    bundle = _bundle(_plan(personal=config), tmp_path, u_1={"hide_in_share": True})
    shown = [s for c in bundle.cards for s in c.get("stickers", [])]
    shown += [s for p in bundle.personal_bundles for c in p["cards"] for s in c.get("stickers", [])]
    assert len(bundle.personal_bundles) == 9
    assert len(shown) == 12 + 8 * 6 + 1
    assert all(s["dataUri"] for s in shown)
    assert set(bundle.embedded_assets) == {s["md5"] for s in shown}


def test_a_size_limit_costs_every_member_a_little() -> None:
    from app.recap.pools import personal_stickers, pictures_on_show

    payload = _payload()
    order = pictures_on_show([], [personal_stickers(payload, mk)[:6] for mk in MEMBERS])
    assert order[:10] == [_md5(1000 + who * 100) for who in range(10)]
    assert len(order) == len(set(order)) == 60


def test_partners_use_every_interaction_and_skip_hidden_members_and_bots() -> None:
    ctx = _privacy(u_0={"hide_in_share": True}, u_1={"is_bot_confirmed": True})
    partners = personal_partners(_payload(), ctx)
    assert [(c.label, c.count) for c in partners[MEMBERS[8]]] == [("成员10", 4)]
    assert partners[MEMBERS[8]][0].extra == "主动 3 次，收到 1 次"
    assert set(partners) == {MEMBERS[8], MEMBERS[9]}


def test_members_without_a_page_are_left_out() -> None:
    ctx = _privacy(u_0={"hide_in_share": True}, u_1={"is_bot_confirmed": True})
    assert personal_page_members(_payload(), ctx, enabled=True) == MEMBERS[2:]


@pytest.mark.parametrize(("enabled", "anonymous"), [(False, False), (True, True)])
def test_no_personal_pages_when_off_or_anonymous(enabled: bool, anonymous: bool) -> None:
    assert not personal_page_members(_payload(), _privacy(anonymous=anonymous), enabled=enabled)


def test_candidates_never_name_hidden_members() -> None:
    payload = _payload()
    cloud = payload["metrics"]["word.overview"]["data"]["cloud"]
    cloud.insert(0, {"term": "张小明", "doc_freq": 99})
    ctx = _privacy(u_0={"hide_in_share": True, "latest_nickname": "张小明"})
    cards = [*group_choices(_plan(), payload, ctx), *personal_choices(payload, ctx, MEMBERS[2])]
    text = " ".join(
        f"{c.label} {c.extra}" for card in cards for b in card.blocks for c in b.candidates
    )
    assert "张小明" not in text and "成员3" in text


def test_ai_copy_that_mentions_removed_content_is_flagged() -> None:
    picks = RecapBlockConfig(picks=("词05",))
    plan = _plan({"topics-words": {"words": picks}})
    rows = [{"slot": "narrative", "text": "大家总说词00，也说词05和词40。"}]
    flags = removed_content_flags(plan, _payload(), _privacy(), rows, [], {})
    assert len(flags) == 1 and "词00" in flags[0]
    assert removed_content_flags(_plan(), _payload(), _privacy(), rows, [], {}) == []


def test_member_keys_of_choices_stay_out_of_the_bundle() -> None:
    config = RecapPersonalConfig(picks={MEMBERS[2]: {"personal-vocab/words": ("口头禅3",)}})
    plan = _plan(personal=config, ai_content=RecapAiContent())
    assert MEMBERS[2] not in _bundle(plan).model_dump_json()


def test_long_chains_show_their_first_half_and_private_ones_are_left_out() -> None:
    payload = _payload()
    texts = [
        "今天晚上我们一起去吃火锅吧好不好呀",
        "好耶",
        "长" * 90,
        "加我微信 13800138000",
        "张小明又迟到了今天谁去接他一下",
    ]
    payload["metrics"]["meme.overview"]["data"]["repeat"]["top_chains"] = [
        {"text": t, "length": 9 - i, "unique_users": 3, "start_ts_ms": i}
        for i, t in enumerate(texts)
    ]
    ctx = _privacy(u_0={"hide_in_share": True, "latest_nickname": "张小明"})
    labels = [c.label for c in repeat_chains(payload, ctx, allow_quotes=True)]
    assert labels == ["今天晚上我们一起去…", "好耶", "长" * 20 + "…"]
    assert repeat_chains(payload, ctx, allow_quotes=False) == []


def test_the_table_of_contents_has_a_switch_for_the_group_and_for_personal_pages() -> None:
    bundle = _bundle(_plan())
    assert bundle.show_contents and bundle.show_personal_contents
    bundle = _bundle(_plan(personal=RecapPersonalConfig(show_contents=False)))
    assert bundle.show_contents and not bundle.show_personal_contents
    assert not _bundle(_plan(show_contents=False)).show_contents
