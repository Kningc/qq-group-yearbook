"""ShareRedactor: single privacy redaction gate for quick previews and Recap Studio bundles."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from app.domain.contracts import ShareSafeBundle
from app.domain.entities import AnalysisSnapshot, MemberProfile
from app.domain.enums import SnapshotStatus
from app.domain.metrics import MetricResult
from app.domain.privacy import PrivacyPolicy
from app.domain.recap_models import RecapPlan, StoredSnapshotRecord
from app.recap.ai_sections import attach_personal_ai, poster_ai_lines, redact_ai_sections
from app.recap.group_cards import build_group_card
from app.recap.media_embedder import embed_controlled_stickers
from app.recap.personal_builder import build_personal_bundles
from app.recap.planner import classify_period_adaptation
from app.recap.privacy_guard import (
    LivePrivacyContext,
    build_live_privacy_context,
    contains_sensitive_share_term,
    resolve_member_placeholders,
    resolve_safe_share_name,
    sanitize_share_text,
    scan_manual_copy_privacy,
)
from app.recap.quick_preview import build_quick_preview_bundle as _build_quick_preview


class ShareRedactorImpl:
    """Whitelisted ShareSafeBundle builder applying live privacy overrides."""

    def build_quick_preview_bundle(
        self,
        *,
        group_name: str,
        members: Sequence[MemberProfile],
        metrics: Mapping[str, MetricResult[Any]],
        theme_id: str = "yearbook",
        frozen: bool = False,
    ) -> ShareSafeBundle:
        """Build a privacy-safe quick preview SceneBundle from evaluated L1 metrics."""
        return _build_quick_preview(
            group_name=group_name,
            members=members,
            metrics=metrics,
            theme_id=theme_id,
            frozen=frozen,
        )

    def build_studio_bundle(
        self,
        *,
        plan: RecapPlan,
        snapshot: StoredSnapshotRecord,
        live_members: Sequence[MemberProfile],
        persisted_overrides: Sequence[Mapping[str, Any]] = (),
        asset_resolver: Callable[[str], str | None] | None = None,
        theme_id_override: str | None = None,
        source_imports_removed: bool = False,
    ) -> tuple[ShareSafeBundle, dict[str, str]]:
        """Build a full dual-perspective ShareSafeBundle with live privacy priority override."""
        payload = snapshot.payload
        metrics = payload.get("metrics") or {}
        priv_opts = plan.privacy_options
        privacy_ctx = build_live_privacy_context(
            group_id=plan.group_id,
            snapshot_member_dir=payload.get("member_directory") or {},
            live_members=live_members,
            persisted_overrides=persisted_overrides,
            anonymous_mode=priv_opts.anonymous_mode,
        )

        ov = (metrics.get("group.overview") or {}).get("data") or {}
        first_date = payload.get("first_date") or ov.get("first_date")
        last_date = payload.get("last_date") or ov.get("last_date")
        span_days = int(payload.get("span_calendar_days") or ov.get("span_calendar_days", 0))
        active_days = int(payload.get("active_days") or ov.get("active_days", 0))
        complete_months = len(payload.get("complete_months") or [])
        adaptation = classify_period_adaptation(
            span_days,
            complete_months,
            first_date=str(first_date) if first_date else None,
            last_date=str(last_date) if last_date else None,
        )
        period_label = (
            f"{first_date} 至 {last_date}（{span_days} 自然日 / {active_days} 活跃日）"
            if first_date and last_date
            else "暂无有效发言记录"
        )

        candidate_md5s = self._collect_top_sticker_md5s(payload)
        embedded_assets, embedded_bytes = embed_controlled_stickers(
            candidate_md5s,
            asset_resolver=asset_resolver,
            enabled=priv_opts.embed_stickers,
            max_px=priv_opts.sticker_max_px,
            max_total_bytes=priv_opts.embed_max_total_bytes,
        )

        ai_review_flags: list[str] = []
        raw_title, f_t = resolve_member_placeholders(
            plan.title, privacy_ctx, field_label="报告标题"
        )
        raw_subtitle, f_s = resolve_member_placeholders(
            plan.subtitle, privacy_ctx, field_label="报告副标题"
        )
        raw_epilogue, f_e = resolve_member_placeholders(
            plan.epilogue, privacy_ctx, field_label="回顾结语"
        )
        ai_review_flags.extend([*f_t, *f_s, *f_e])

        manual_copy_fields: list[tuple[str, str]] = [
            ("报告标题", raw_title),
            ("报告副标题", raw_subtitle),
            ("回顾结语", raw_epilogue),
        ]

        # Only include pinned items when BOTH `events-highlights` is enabled AND user selected pins
        highlights_enabled = any(
            m.id == "events-highlights" and m.enabled and not m.auto_omitted for m in plan.modules
        )
        selected_pins = (
            self._redact_selected_pins(
                payload=payload,
                pinned_ids=plan.pinned_ids,
                privacy_ctx=privacy_ctx,
                allow_quotes=priv_opts.allow_selected_quotes,
                ai_review_flags=ai_review_flags,
                manual_copy_fields=manual_copy_fields,
            )
            if (highlights_enabled and len(plan.pinned_ids) > 0)
            else []
        )

        resolved_title = sanitize_share_text(raw_title, privacy_ctx)
        resolved_subtitle = sanitize_share_text(raw_subtitle, privacy_ctx)
        resolved_epilogue = sanitize_share_text(raw_epilogue, privacy_ctx)

        cards: list[dict[str, Any]] = []
        for mod in plan.modules:
            if not mod.enabled or mod.auto_omitted:
                continue
            r_title, ft = resolve_member_placeholders(
                mod.title, privacy_ctx, field_label=f"模块标题({mod.id})"
            )
            r_sub, fs = resolve_member_placeholders(
                mod.subtitle, privacy_ctx, field_label=f"模块副标题({mod.id})"
            )
            r_note, fn = resolve_member_placeholders(
                mod.note, privacy_ctx, field_label=f"模块注释({mod.id})"
            )
            r_ai, fa = resolve_member_placeholders(
                mod.ai_copy, privacy_ctx, field_label=f"AI 文案({mod.id})"
            )
            ai_review_flags.extend([*ft, *fs, *fn, *fa])
            manual_copy_fields.extend(
                [
                    (f"模块标题({mod.id})", r_title),
                    (f"模块副标题({mod.id})", r_sub),
                    (f"模块注释({mod.id})", r_note),
                ]
            )

            card = build_group_card(
                mod=mod,
                title=sanitize_share_text(r_title, privacy_ctx),
                subtitle=sanitize_share_text(r_sub, privacy_ctx),
                note=sanitize_share_text(r_note, privacy_ctx),
                ai_copy=sanitize_share_text(r_ai, privacy_ctx),
                epilogue_text=resolved_epilogue,
                payload=payload,
                privacy_ctx=privacy_ctx,
                embedded_assets=embedded_assets,
                selected_pins=selected_pins,
                allow_selected_quotes=priv_opts.allow_selected_quotes,
            )
            if card is not None:
                cards.append(card)

        ai_all = redact_ai_sections(
            plan.ai_content,
            payload,
            privacy_ctx,
            ai_review_flags,
            frozen=plan.status == SnapshotStatus.FROZEN,
        )
        for card in cards:
            card["aiSections"] = [s for s in ai_all if s["slot"] == card["id"]]

        manual_warnings = scan_manual_copy_privacy(manual_copy_fields, privacy_ctx)

        personal_bundles, mk_to_pid = build_personal_bundles(
            snapshot_payload=payload,
            privacy_ctx=privacy_ctx,
            period_label=period_label,
            period_badge=adaptation.period_badge,
            group_title=resolved_title,
            enable_personal_views=priv_opts.enable_personal_views,
            embedded_assets=embedded_assets,
        )

        attach_personal_ai(plan.ai_content, ai_all, personal_bundles, mk_to_pid)

        privacy_warnings: list[str] = []
        if privacy_ctx.hidden_keys:
            privacy_warnings.append(
                f"已按最新隐私策略隐藏 {len(privacy_ctx.hidden_keys)} 位成员"
                "（榜单、搭档、个人入口与占位文案已同步生效）"
            )
        if priv_opts.anonymous_mode:
            privacy_warnings.append("已开启全员匿名代号模式，所有成员显示名均已替换为匿名编号")
        if plan.status == SnapshotStatus.FROZEN and privacy_ctx.privacy_changed_since_snapshot:
            privacy_warnings.append(
                "冻结报告统计数值保持锁定不变，最新隐私变更已实时覆盖并可能触发局部重排"
            )
        removed_flag = (
            source_imports_removed or plan.source_imports_removed or snapshot.source_imports_removed
        )
        if removed_flag:
            privacy_warnings.append("源导入已移除：当前内容基于已冻结的离线快照呈现")

        poster_summary = build_poster_summary(
            payload=payload,
            privacy_ctx=privacy_ctx,
            embedded_assets=embedded_assets,
            selected_pins=selected_pins,
            period_badge=adaptation.period_badge,
        )
        poster_summary["aiLines"] = poster_ai_lines(ai_all)

        bundle = ShareSafeBundle(
            schema_version="2.0.0",
            plan_id=str(plan.plan_id),
            theme_id=theme_id_override or plan.theme_id,
            group_title=resolved_title,
            subtitle=resolved_subtitle,
            epilogue=resolved_epilogue,
            period_label=period_label,
            period_mode=plan.period_mode,
            period_badge=adaptation.period_badge,
            status=plan.status.value,
            frozen=plan.status == SnapshotStatus.FROZEN,
            source_imports_removed=removed_flag,
            version_pins=plan.version_pins.model_dump(mode="json"),
            privacy_options=priv_opts.model_dump(mode="json"),
            cards=cards,
            personal_bundles=personal_bundles,
            pinned_highlights=selected_pins,
            embedded_assets=embedded_assets,
            embedded_asset_bytes=embedded_bytes,
            privacy_warnings=privacy_warnings,
            manual_copy_warnings=manual_warnings,
            ai_review_flags=list(dict.fromkeys(ai_review_flags)),
            ai_sections=[s for s in ai_all if s["slot"] == "narrative"],
            poster_summary=poster_summary,
        )
        return bundle, mk_to_pid

    def redact_frozen_network(
        self,
        *,
        plan: RecapPlan,
        snapshot: StoredSnapshotRecord,
        live_members: Sequence[MemberProfile],
        persisted_overrides: Sequence[Mapping[str, Any]] = (),
        layer: str = "merged",
    ) -> dict[str, Any]:
        """Extract frozen/snapshot interaction network and apply ONLY live privacy overrides."""
        payload = snapshot.payload
        privacy_ctx = build_live_privacy_context(
            group_id=plan.group_id,
            snapshot_member_dir=payload.get("member_directory") or {},
            live_members=live_members,
            persisted_overrides=persisted_overrides,
            anonymous_mode=plan.privacy_options.anonymous_mode,
        )
        net_entry = (payload.get("metrics") or {}).get("social.network") or {}
        net_data = net_entry.get("data") or {}
        raw_nodes = list(net_data.get("nodes") or [])
        layers_map = dict(net_data.get("layers") or {})
        chosen_layer = layer if layer in layers_map else "merged"
        raw_edges = list(layers_map.get(chosen_layer) or [])

        visible_nodes = [
            nd for nd in raw_nodes if str(nd.get("member_key", "")) not in privacy_ctx.hidden_keys
        ]
        visible_keys = {str(nd.get("member_key", "")) for nd in visible_nodes}
        visible_edges = [
            e
            for e in raw_edges
            if str(e.get("source", "")) in visible_keys and str(e.get("target", "")) in visible_keys
        ]

        members_map: dict[str, dict[str, Any]] = {}
        for m in privacy_ctx.effective_members:
            mk = str(m.member_key)
            members_map[mk] = {
                "member_key": mk,
                "display_name": resolve_safe_share_name(privacy_ctx, mk),
                "hide_in_share": mk in privacy_ctx.hidden_keys,
                "is_bot_confirmed": m.is_bot_confirmed,
            }

        return {
            "plan_id": str(plan.plan_id),
            "status": plan.status.value,
            "scope": str(plan.version_pins.filter_preset.get("interaction_scope", "all")),
            "layer": chosen_layer,
            "nodes": visible_nodes,
            "view_edges": visible_edges,
            "members": members_map,
        }

    def _collect_top_sticker_md5s(self, payload: Mapping[str, Any]) -> list[str]:
        md5s: list[str] = []
        em = ((payload.get("metrics") or {}).get("emote.overview") or {}).get("data") or {}
        for st in (em.get("pack") or {}).get("top_stickers") or []:
            if st.get("md5"):
                md5s.append(str(st["md5"]).lower())
        for raw in (payload.get("personal_raw") or {}).values():
            for st in (raw.get("top_stickers") or [])[:4]:
                if st.get("md5"):
                    md5s.append(str(st["md5"]).lower())
        return list(dict.fromkeys(md5s))[:24]

    def _redact_selected_pins(
        self,
        *,
        payload: Mapping[str, Any],
        pinned_ids: Sequence[str],
        privacy_ctx: LivePrivacyContext,
        allow_quotes: bool,
        ai_review_flags: list[str],
        manual_copy_fields: list[tuple[str, str]],
    ) -> list[dict[str, Any]]:
        wanted = set(pinned_ids)
        if not wanted:
            return []
        all_pins = list(payload.get("pinned_items") or [])
        chosen = [p for p in all_pins if str(p.get("pin_id")) in wanted]

        redacted: list[dict[str, Any]] = []
        for p in chosen:
            raw_t, ft = resolve_member_placeholders(
                str(p.get("title", "")), privacy_ctx, field_label="钉选名场面标题"
            )
            raw_s, fs = resolve_member_placeholders(
                str(p.get("summary", "")), privacy_ctx, field_label="钉选名场面摘要"
            )
            ai_review_flags.extend([*ft, *fs])
            manual_copy_fields.append(("钉选名场面标题", raw_t))
            manual_copy_fields.append(("钉选名场面摘要", raw_s))

            quotes_out: list[dict[str, Any]] = []
            if allow_quotes:
                for q in (p.get("quotes") or [])[:4]:
                    q_mk = str(q.get("member_key", ""))
                    if q_mk in privacy_ctx.hidden_keys:
                        continue
                    q_raw, fq = resolve_member_placeholders(
                        str(q.get("text", "")), privacy_ctx, field_label="精选原文片段"
                    )
                    ai_review_flags.extend(fq)
                    manual_copy_fields.append(("精选原文片段", q_raw))
                    quotes_out.append(
                        {
                            "sender": resolve_safe_share_name(privacy_ctx, q_mk),
                            "tsLabel": str(q.get("ts_label", "")),
                            "text": sanitize_share_text(q_raw, privacy_ctx),
                        }
                    )
            redacted.append(
                {
                    "pinId": str(p.get("pin_id", "")),
                    "sourceType": str(p.get("source_type", "highlight")),
                    "title": sanitize_share_text(raw_t, privacy_ctx),
                    "summary": sanitize_share_text(raw_s, privacy_ctx),
                    "quotes": quotes_out,
                }
            )
        return redacted

    def build_scene_bundle(
        self,
        plan: dict[str, Any],
        snapshot: AnalysisSnapshot,
        live_privacy_policy: PrivacyPolicy,
    ) -> ShareSafeBundle:
        """`ShareRedactor` protocol implementation."""
        _ = (snapshot, live_privacy_policy)
        return ShareSafeBundle(
            schema_version="2.0.0",
            theme_id=str(plan.get("theme_id", "yearbook")),
            group_title=str(plan.get("group_title", "群聊回顾")),
            period_label=str(plan.get("period_label", "")),
            frozen=snapshot.status.value == "frozen",
            cards=list(plan.get("cards", [])),
        )


def build_poster_summary(
    *,
    payload: Mapping[str, Any],
    privacy_ctx: LivePrivacyContext,
    embedded_assets: Mapping[str, str],
    selected_pins: list[dict[str, Any]],
    period_badge: str,
) -> dict[str, Any]:
    """Assemble compact privacy-safe poster summary data reused by group posters & previews."""
    metrics = payload.get("metrics") or {}
    ov = (metrics.get("group.overview") or {}).get("data") or {}
    funnel = ov.get("funnel") or {}
    rh = (metrics.get("time.rhythm") or {}).get("data") or {}
    wd = (metrics.get("word.overview") or {}).get("data") or {}
    em = (metrics.get("emote.overview") or {}).get("data") or {}
    sc = (metrics.get("social.interactions") or {}).get("data") or {}
    pr = (metrics.get("person.profiles") or {}).get("data") or {}

    def _vis(mk: str) -> bool:
        return bool(mk) and mk not in privacy_ctx.hidden_keys

    def _name(mk: str) -> str:
        return resolve_safe_share_name(privacy_ctx, mk)

    top_speakers = [
        {"name": _name(str(p["member_key"])), "count": int(p["valid_message_count"])}
        for p in (pr.get("profiles") or [])
        if _vis(str(p.get("member_key", "")))
    ][:5]
    top_pairs = [
        {
            "label": f"{_name(str(p['member_a']))} × {_name(str(p['member_b']))}",
            "count": int(p["total"]),
        }
        for p in (sc.get("top_mutual_pairs") or [])
        if _vis(str(p.get("member_a", ""))) and _vis(str(p.get("member_b", "")))
    ][:4]
    top_words = [
        str(w["term"])
        for w in (wd.get("cloud") or [])
        if not contains_sensitive_share_term(str(w.get("term", "")), privacy_ctx)
    ][:8]
    top_stickers = [
        {
            "md5": str(st["md5"]).lower(),
            "count": int(st["count"]),
            "dataUri": embedded_assets.get(str(st["md5"]).lower()),
        }
        for st in ((em.get("pack") or {}).get("top_stickers") or [])[:6]
    ]
    return {
        "periodBadge": period_badge,
        "validMessages": int(funnel.get("valid_message_count", 0)),
        "speakerCount": int(ov.get("speaker_count", 0)),
        "activeDays": int(ov.get("active_days", 0)),
        "spanCalendarDays": int(ov.get("span_calendar_days", 0)),
        "peakHour": int(rh.get("peak_hour", 0)),
        "topSpeakers": top_speakers,
        "topPairs": top_pairs,
        "topWords": top_words,
        "topStickers": top_stickers,
        "highlightTitles": [p["title"] for p in selected_pins[:3]],
    }
