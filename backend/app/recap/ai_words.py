"""AI words taken over from the pages, resolved under the privacy rules of one report."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.domain.mbti import MBTI_DISCLAIMER
from app.domain.recap_models import RecapPlan
from app.recap.privacy_guard import (
    LivePrivacyContext,
    resolve_member_placeholders,
    resolve_safe_share_name,
    sanitize_share_text,
)


def shown_payload(plan: RecapPlan, payload: Mapping[str, Any]) -> dict[str, Any]:
    """The snapshot without AI words when the report has them switched off."""
    if plan.ai_content.show_page_words:
        return dict(payload)
    return {**payload, "ai_notes": {}}


def _raw(payload: Mapping[str, Any], kind: str, target: str) -> Mapping[str, Any] | None:
    note = ((payload.get("ai_notes") or {}).get(kind) or {}).get(target)
    return note if isinstance(note, Mapping) else None


def safe(text: Any, ctx: LivePrivacyContext) -> str:
    named, _flags = resolve_member_placeholders(str(text or ""), ctx, field_label="AI 文案")
    return sanitize_share_text(named, ctx)


def words_for(
    payload: Mapping[str, Any],
    ctx: LivePrivacyContext,
    kind: str,
    target: str,
    *,
    quotes: bool = True,
) -> dict[str, Any] | None:
    """Title, text, comment, and quotes about one thing, if there are any."""
    note = _raw(payload, kind, target)
    if note is None:
        return None
    return {
        "title": safe(note.get("title"), ctx),
        "text": safe(note.get("text"), ctx),
        "quip": safe(note.get("quip"), ctx),
        "quotes": [
            {
                "sender": resolve_safe_share_name(ctx, str(q["member_key"])),
                "tsLabel": str(q.get("time_label") or ""),
                "text": safe(q.get("text"), ctx),
            }
            for q in note.get("quotes") or []
            if quotes and q.get("member_key") and str(q["member_key"]) not in ctx.hidden_keys
        ],
    }


def mbti_of(
    payload: Mapping[str, Any], ctx: LivePrivacyContext, member_key: str, *, reasons: bool
) -> dict[str, Any] | None:
    """Four letters the AI gave a member. A reason goes with its letter: change one, lose both."""
    note = _raw(payload, "mbti", member_key)
    if note is None:
        return None
    code = safe(note.get("title"), ctx).strip().upper()
    axes = (note.get("data") or {}).get("axes") or []
    return {
        "code": code,
        "text": safe(note.get("text"), ctx),
        "quip": safe(note.get("quip"), ctx),
        "axes": [
            {"letter": str(a["letter"]), "name": str(a["name"]), "text": safe(a.get("text"), ctx)}
            for letter, a in zip(code, axes, strict=False)
            if reasons and letter == a.get("letter")
        ],
        "disclaimer": MBTI_DISCLAIMER,
    }


def score_of(payload: Mapping[str, Any], target: str) -> int | None:
    note = _raw(payload, "moment", target)
    return int(note["score"]) if note is not None and note.get("score") else None


def quip_on(payload: Mapping[str, Any], ctx: LivePrivacyContext, term: str) -> str:
    """The comment on a word. What it means is known to the readers and stays on the topics page."""
    note = _raw(payload, "term", term)
    return safe(note.get("quip"), ctx) if note is not None else ""


def too_ordinary(payload: Mapping[str, Any], term: str) -> bool:
    note = _raw(payload, "term", term)
    return note is not None and not note.get("keep", True)
