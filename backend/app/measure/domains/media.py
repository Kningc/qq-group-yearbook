"""Media L1 metrics (strictly Class-A JSON-only facts)."""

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
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric


@register_metric(
    metric_id="media.overview",
    domain="media",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_media_overview(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Class-A pure JSON media breakdown (images, stickers, video, audio, files, cards)."""
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="media.overview",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    image_msg_count = 0
    image_elem_count = 0
    photo_elem_count = 0
    sticker_elem_count = 0
    unknown_image_elem_count = 0
    video_count = 0
    video_valid_duration = 0
    video_total_duration = 0
    audio_count = 0
    audio_valid_duration = 0
    audio_total_duration = 0
    file_count = 0
    file_exts: Counter[str] = Counter()
    json_card_count = 0
    card_apps: Counter[str] = Counter()
    forward_count = 0
    forward_inner_count = 0
    wallet_count = 0
    declared_total_bytes = 0

    photo_md5_counts: Counter[str] = Counter()
    photo_md5_first_ts: dict[str, int] = {}
    photo_md5_users: dict[str, set[str]] = defaultdict(set)

    for m in valid:
        has_img = False
        mk = str(m.member_key)
        for e in m.elements:
            if e.size is not None and e.size > 0:
                declared_total_bytes += e.size

            if e.elem_type == ElementType.IMAGE:
                has_img = True
                image_elem_count += 1
                if e.sub_type == "photo":
                    photo_elem_count += 1
                    if e.md5:
                        md5 = e.md5.lower()
                        photo_md5_counts[md5] += 1
                        photo_md5_first_ts[md5] = min(photo_md5_first_ts.get(md5, m.ts_ms), m.ts_ms)
                        photo_md5_users[md5].add(mk)
                elif e.sub_type == "sticker":
                    sticker_elem_count += 1
                else:
                    unknown_image_elem_count += 1
            elif e.elem_type == ElementType.VIDEO:
                video_count += 1
                if e.duration is not None and e.duration > 0:
                    video_valid_duration += 1
                    video_total_duration += e.duration
            elif e.elem_type == ElementType.AUDIO:
                audio_count += 1
                if e.duration is not None and e.duration > 0:
                    audio_valid_duration += 1
                    audio_total_duration += e.duration
            elif e.elem_type == ElementType.FILE:
                file_count += 1
                ext = str(e.extra_json.get("ext") or "unknown")
                file_exts[ext] += 1
            elif e.elem_type == ElementType.JSON:
                json_card_count += 1
                card_apps[e.app_name or "未知卡片"] += 1
            elif e.elem_type == ElementType.FORWARD:
                forward_count += 1
                forward_inner_count += e.forward_message_count or 0
            elif e.elem_type == ElementType.WALLET:
                wallet_count += 1

        if has_img:
            image_msg_count += 1

    ranked_photos = rank_candidates(
        [
            RankCandidate[dict[str, Any]](
                canonical_key=md5,
                primary_value=float(cnt),
                first_ts_ms=photo_md5_first_ts[md5],
                payload={"md5": md5, "unique_users": len(photo_md5_users[md5])},
            )
            for md5, cnt in photo_md5_counts.items()
        ],
        top_n=20,
    )

    video_dur_avail = (
        AvailabilityStatus.NOT_APPLICABLE
        if video_count == 0
        else (
            AvailabilityStatus.OK if video_valid_duration > 0 else AvailabilityStatus.MISSING_FIELD
        )
    )
    audio_avail = (
        AvailabilityStatus.NOT_APPLICABLE
        if audio_count == 0
        else (AvailabilityStatus.INSUFFICIENT_SAMPLE if audio_count < 5 else AvailabilityStatus.OK)
    )

    unique_photo_md5s = len(photo_md5_counts)
    photo_dedup_rate = (
        round(1.0 - unique_photo_md5s / photo_elem_count, 4) if photo_elem_count > 0 else 0.0
    )

    return MetricResult(
        metric_id="media.overview",
        availability=AvailabilityStatus.OK,
        data={
            "image_msg_count": image_msg_count,
            "image_elem_count": image_elem_count,
            "photo_elem_count": photo_elem_count,
            "sticker_elem_count": sticker_elem_count,
            "unknown_image_elem_count": unknown_image_elem_count,
            "photo_unique_md5_count": unique_photo_md5s,
            "photo_dedup_rate": photo_dedup_rate,
            "top_photos": [
                {
                    "rank": item.rank,
                    "md5": item.canonical_key,
                    "count": int(item.primary_value),
                    "first_ts_ms": item.first_ts_ms,
                    "unique_users": int(item.payload["unique_users"]),
                    "is_tied": item.is_tied,
                }
                for item in ranked_photos.items
            ],
            "top_photos_has_cutoff_tie": ranked_photos.has_cutoff_tie,
            "video": {
                "count": video_count,
                "valid_duration_count": video_valid_duration,
                "total_duration_sec": video_total_duration,
                "duration_availability": video_dur_avail.value,
                "diagnostic_reason": (
                    "视频 duration 字段全为 0 或缺失，隐藏时长统计"
                    if video_dur_avail == AvailabilityStatus.MISSING_FIELD
                    else None
                ),
            },
            "audio": {
                "count": audio_count,
                "valid_duration_count": audio_valid_duration,
                "total_duration_sec": audio_total_duration,
                "availability": audio_avail.value,
            },
            "file": {
                "count": file_count,
                "by_extension": [
                    {"ext": ext, "count": cnt} for ext, cnt in file_exts.most_common(10)
                ],
            },
            "cards": {
                "count": json_card_count,
                "by_app": [
                    {"app_name": app, "count": cnt} for app, cnt in card_apps.most_common(10)
                ],
            },
            "forward": {
                "pack_count": forward_count,
                "inner_message_count": forward_inner_count,
            },
            "wallet_count": wallet_count,
            "declared_total_bytes": declared_total_bytes,
        },
        denominators={"valid_message_count": len(valid)},
    )
