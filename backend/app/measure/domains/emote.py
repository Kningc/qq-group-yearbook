"""Four-category emote L1 metrics (strictly Class-A JSON-only facts)."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from app.domain.enums import (
    AvailabilityStatus,
    ElementType,
    EvidenceTier,
    MetricClass,
    MetricLayer,
)
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.domains.qq_faces import resolve_qq_face
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric


@register_metric(
    metric_id="emote.overview",
    domain="emote",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    algorithm_version="1.1.0",  # more face names
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_emote_overview(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Four-category emote statistics: QQ face (+super), market face (+tabName), stickers, Emoji."""
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="emote.overview",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    by_hour = [0] * 24
    by_weekday = [0] * 7
    by_month: Counter[str] = Counter()

    face_total = 0
    super_face_total = 0
    face_counts: Counter[str] = Counter()
    face_first_ts: dict[str, int] = {}
    face_super_meta: dict[str, dict[str, Any]] = {}

    market_total = 0
    market_counts: Counter[str] = Counter()
    market_first_ts: dict[str, int] = {}
    market_meta: dict[str, dict[str, Any]] = {}
    album_counts: Counter[str] = Counter()
    album_first_ts: dict[str, int] = {}

    sticker_total = 0
    sticker_msg_count = 0
    sticker_counts: Counter[str] = Counter()
    sticker_first_ts: dict[str, int] = {}
    sticker_users: dict[str, set[str]] = defaultdict(set)
    member_sticker_counts: Counter[str] = Counter()
    member_sticker_first_ts: dict[str, int] = {}

    emoji_total = 0
    emoji_counts: Counter[str] = Counter()
    emoji_first_ts: dict[str, int] = {}

    time_parts = ctx.valid_time_parts()
    for m, (_d, wd, hr, mk_month) in zip(valid, time_parts, strict=True):
        member_key = str(m.member_key)
        msg_emote_hits = 0
        has_sticker = False

        for e in m.elements:
            if e.elem_type == ElementType.FACE:
                face_total += 1
                msg_emote_hits += 1
                fid = e.face_id or "unknown"
                face_counts[fid] += 1
                face_first_ts[fid] = min(face_first_ts.get(fid, m.ts_ms), m.ts_ms)
                if any(k in e.extra_json for k in ("randomType", "resultId", "chainCount")):
                    super_face_total += 1
                    face_super_meta.setdefault(fid, dict(e.extra_json))

            elif e.elem_type == ElementType.MARKET_FACE:
                market_total += 1
                msg_emote_hits += 1
                eid = e.emoji_id or "unknown"
                market_counts[eid] += 1
                market_first_ts[eid] = min(market_first_ts.get(eid, m.ts_ms), m.ts_ms)
                market_meta.setdefault(
                    eid,
                    {
                        "emoji_id": eid,
                        "emoji_package_id": e.emoji_package_id,
                        "tab_name": e.tab_name,
                    },
                )
                if e.tab_name:
                    album_counts[e.tab_name] += 1
                    album_first_ts[e.tab_name] = min(
                        album_first_ts.get(e.tab_name, m.ts_ms), m.ts_ms
                    )

            elif e.elem_type == ElementType.IMAGE and e.sub_type == "sticker":
                sticker_total += 1
                msg_emote_hits += 1
                has_sticker = True
                member_sticker_counts[member_key] += 1
                member_sticker_first_ts[member_key] = min(
                    member_sticker_first_ts.get(member_key, m.ts_ms), m.ts_ms
                )
                if e.md5:
                    md5 = e.md5.lower()
                    sticker_counts[md5] += 1
                    sticker_first_ts[md5] = min(sticker_first_ts.get(md5, m.ts_ms), m.ts_ms)
                    sticker_users[md5].add(member_key)

        if has_sticker:
            sticker_msg_count += 1

        for cluster in m.emojis:
            emoji_total += 1
            msg_emote_hits += 1
            emoji_counts[cluster] += 1
            emoji_first_ts[cluster] = min(emoji_first_ts.get(cluster, m.ts_ms), m.ts_ms)

        if msg_emote_hits > 0:
            by_hour[hr] += msg_emote_hits
            by_weekday[wd] += msg_emote_hits
            by_month[mk_month] += msg_emote_hits

    ranked_faces = rank_candidates(
        [
            RankCandidate(
                canonical_key=fid,
                primary_value=float(cnt),
                first_ts_ms=face_first_ts[fid],
                payload={"face_id": fid, "is_super": fid in face_super_meta},
            )
            for fid, cnt in face_counts.items()
        ],
        top_n=20,
    )
    ranked_market = rank_candidates(
        [
            RankCandidate(
                canonical_key=eid,
                primary_value=float(cnt),
                first_ts_ms=market_first_ts[eid],
                payload=market_meta[eid],
            )
            for eid, cnt in market_counts.items()
        ],
        top_n=20,
    )
    ranked_albums = rank_candidates(
        [
            RankCandidate(
                canonical_key=tab,
                primary_value=float(cnt),
                first_ts_ms=album_first_ts[tab],
                payload={"tab_name": tab},
            )
            for tab, cnt in album_counts.items()
        ],
        top_n=15,
    )
    ranked_stickers = rank_candidates(
        [
            RankCandidate[dict[str, Any]](
                canonical_key=md5,
                primary_value=float(cnt),
                first_ts_ms=sticker_first_ts[md5],
                payload={"md5": md5, "unique_users": len(sticker_users[md5])},
            )
            for md5, cnt in sticker_counts.items()
        ],
        top_n=20,
    )
    ranked_sticker_users = rank_candidates(
        [
            RankCandidate(
                canonical_key=mk,
                primary_value=float(cnt),
                first_ts_ms=member_sticker_first_ts[mk],
                payload={"member_key": mk},
            )
            for mk, cnt in member_sticker_counts.items()
        ],
        top_n=15,
    )
    ranked_emojis = rank_candidates(
        [
            RankCandidate(
                canonical_key=cl,
                primary_value=float(cnt),
                first_ts_ms=emoji_first_ts[cl],
                payload={"cluster": cl},
            )
            for cl, cnt in emoji_counts.items()
        ],
        top_n=20,
    )

    total_emotes = face_total + market_total + sticker_total + emoji_total
    valid_cnt = len(valid)
    avail = AvailabilityStatus.OK if total_emotes > 0 else AvailabilityStatus.VALID_ZERO

    return MetricResult(
        metric_id="emote.overview",
        availability=avail,
        data={
            "total_emote_count": total_emotes,
            "qq_face_count": face_total,
            "market_face_count": market_total,
            "sticker_count": sticker_total,
            "unicode_emoji_count": emoji_total,
            "by_hour": by_hour,
            "by_weekday": by_weekday,
            "by_month": [{"month": m, "count": by_month[m]} for m in sorted(by_month.keys())],
            "face": {
                "total_count": face_total,
                "unique_id_count": len(face_counts),
                "super_face_count": super_face_total,
                "top_faces": [
                    {
                        "rank": it.rank,
                        "face_id": it.canonical_key,
                        "label": resolve_qq_face(it.canonical_key)[0],
                        "icon": resolve_qq_face(it.canonical_key)[1],
                        "count": int(it.primary_value),
                        "is_super": bool(it.payload["is_super"]),
                        "is_tied": it.is_tied,
                    }
                    for it in ranked_faces.items
                ],
            },
            "market": {
                "total_count": market_total,
                "unique_id_count": len(market_counts),
                "top_market_faces": [
                    {
                        "rank": it.rank,
                        "emoji_id": it.canonical_key,
                        "emoji_package_id": it.payload.get("emoji_package_id"),
                        "tab_name": it.payload.get("tab_name"),
                        "count": int(it.primary_value),
                        "is_tied": it.is_tied,
                    }
                    for it in ranked_market.items
                ],
                "top_albums": [
                    {
                        "rank": it.rank,
                        "tab_name": it.canonical_key,
                        "count": int(it.primary_value),
                        "is_tied": it.is_tied,
                    }
                    for it in ranked_albums.items
                ],
            },
            "pack": {
                "total_count": sticker_total,
                "sticker_msg_count": sticker_msg_count,
                "per_100_valid_msgs": round((sticker_total / valid_cnt) * 100.0, 2),
                "sticker_msg_share": round(sticker_msg_count / valid_cnt, 4),
                "unique_md5_count": len(sticker_counts),
                "reused_md5_count": sum(1 for c in sticker_counts.values() if c >= 2),
                "multi_user_md5_count": sum(1 for u in sticker_users.values() if len(u) >= 2),
                "top_stickers": [
                    {
                        "rank": it.rank,
                        "md5": it.canonical_key,
                        "count": int(it.primary_value),
                        "first_ts_ms": it.first_ts_ms,
                        "unique_users": int(it.payload["unique_users"]),
                        "is_tied": it.is_tied,
                    }
                    for it in ranked_stickers.items
                ],
                "has_cutoff_tie": ranked_stickers.has_cutoff_tie,
                "top_users": [
                    {
                        "rank": it.rank,
                        "member_key": it.canonical_key,
                        "count": int(it.primary_value),
                        "is_tied": it.is_tied,
                    }
                    for it in ranked_sticker_users.items
                ],
            },
            "emoji": {
                "total_count": emoji_total,
                "unique_cluster_count": len(emoji_counts),
                "top_emojis": [
                    {
                        "rank": it.rank,
                        "cluster": it.canonical_key,
                        "count": int(it.primary_value),
                        "is_tied": it.is_tied,
                    }
                    for it in ranked_emojis.items
                ],
            },
        },
        denominators={"valid_message_count": valid_cnt},
    )
