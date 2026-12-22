"""Renders attached AI copy into the share bundle under the latest privacy rules (ADR-005 §7)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.domain.ai_models import AI_TASK_VERSION, SectionKind
from app.domain.ai_stats import build_stat_table, resolve_stat_placeholders
from app.domain.recap_models import AttachedAiSection, RecapAiContent
from app.recap.privacy_guard import (
    LivePrivacyContext,
    resolve_member_placeholders,
    resolve_safe_share_name,
    sanitize_share_text,
)

MAX_POSTER_LINES = 2


def _visible(section: AttachedAiSection, content: RecapAiContent) -> bool:
    if section.kind == SectionKind.AWARD:
        return content.show_awards
    if section.kind == SectionKind.THEATRE:
        return content.show_theatre
    return content.show_interpretation


def redact_ai_sections(
    content: RecapAiContent,
    payload: Mapping[str, Any],
    ctx: LivePrivacyContext,
    review_flags: list[str],
    *,
    frozen: bool,
) -> list[dict[str, Any]]:
    """Resolve names and numbers of every displayed section; drop those about hidden members."""
    if not content.sections:
        return []
    table = build_stat_table(payload.get("metrics") or {})
    values = {key: stat.text for key, stat in table.items()}
    out: list[dict[str, Any]] = []

    for s in content.sections:
        if not _visible(s, content) or not s.publishable:
            continue
        if not frozen and s.verified_version != AI_TASK_VERSION:
            review_flags.append("草稿里有按旧规则核验的 AI 文案，已暂时撤下，请重新放入或重新生成")
            continue
        if s.subject_member_key in ctx.hidden_keys:
            review_flags.append("一段以已隐藏成员为主角的 AI 文案已撤下，请人工复核")
            continue
        label = f"AI 文案（{s.kind.value}）"
        missing = False
        anonymized = False

        def text(raw: str, label: str = label) -> str:
            nonlocal missing, anonymized
            numbered, unknown, hidden_stat = resolve_stat_placeholders(
                raw, values, hidden_member_keys=ctx.hidden_keys
            )
            named, flags = resolve_member_placeholders(numbered, ctx, field_label=label)
            missing = missing or bool(unknown)
            anonymized = anonymized or hidden_stat or bool(flags)
            return sanitize_share_text(named, ctx)

        quotes = [q for q in s.quotes if q.member_key not in ctx.hidden_keys]
        row: dict[str, Any] = {
            "id": s.section_id,
            "kind": s.kind.value,
            "slot": s.slot,
            "tier": s.evidence_tier.value,
            "title": text(s.title),
            "text": text(s.text),
            "quotes": [
                {
                    "sender": resolve_safe_share_name(ctx, q.member_key) if q.member_key else "",
                    "tsLabel": q.time_label,
                    "text": text(q.text),
                }
                for q in quotes
            ],
            "lines": [{"speaker": text(x.speaker), "text": text(x.text)} for x in s.lines],
            "subject": (
                resolve_safe_share_name(ctx, s.subject_member_key) if s.subject_member_key else None
            ),
            "evidenceCount": len(s.evidence_ids),
            "evidenceLabels": list(s.evidence_labels[:4]),
            "coverageRatio": s.coverage_ratio,
            "coverageNote": s.coverage_note,
            "reviewed": s.requires_human_review,
            "edited": s.edited,
        }
        if missing:
            review_flags.append("一段 AI 文案引用了本报告没有的统计，已撤下，请重新生成")
            continue
        if anonymized or len(quotes) != len(s.quotes):
            review_flags.append(
                "一段 AI 文案提到已隐藏的成员，已改为匿名代号并删除其引语，请人工复核"
            )
        out.append(row)
    return out


def attach_personal_ai(
    content: RecapAiContent,
    rows: Sequence[dict[str, Any]],
    personal_bundles: Sequence[dict[str, Any]],
    member_to_person: Mapping[str, str],
) -> None:
    """Put personal copy on its owner's page only."""
    subjects = {s.section_id: s.subject_member_key for s in content.sections}
    by_person = {str(p["personId"]): p for p in personal_bundles}
    for person in personal_bundles:
        person["aiSections"] = []
    for row in rows:
        if row["slot"] != "personal":
            continue
        owner = by_person.get(member_to_person.get(subjects.get(row["id"]) or "", ""))
        if owner is not None:
            owner["aiSections"].append(row)
    for person in personal_bundles:
        person["aiLines"] = _lines(person["aiSections"])


def _lines(rows: Sequence[dict[str, Any]]) -> list[str]:
    order = {SectionKind.CLOSING.value: 0, SectionKind.MICROCOPY.value: 1}
    ranked = sorted(rows, key=lambda r: order.get(str(r["kind"]), 2))
    return [str(r["text"]) for r in ranked if r["text"]][:MAX_POSTER_LINES]


def poster_ai_lines(rows: Sequence[dict[str, Any]]) -> list[str]:
    """Copy for the group poster: poster closings first, then the narrative closing."""
    poster = [r for r in rows if r["slot"] == "poster"]
    narrative = [
        r for r in rows if r["slot"] == "narrative" and r["kind"] == SectionKind.CLOSING.value
    ]
    overview = [r for r in rows if r["slot"] == "group-overview"]
    return _lines(poster or narrative or overview)
