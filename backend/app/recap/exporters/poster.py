"""High-DPI zero-network PNG poster renderer for Group & Personal perspectives (Pillow)."""

from __future__ import annotations

import io
from typing import Any

from PIL import Image, ImageDraw

from app.domain.contracts import ShareSafeBundle
from app.domain.errors import NotFoundError
from app.domain.recap_models import ThemePalette
from app.recap.exporters.poster_canvas import (
    draw_ai_card,
    draw_sticker_row,
    load_font,
    wrap_text,
)
from app.recap.theme_registry import DEFAULT_THEME_REGISTRY


def render_poster_png(
    bundle: ShareSafeBundle,
    *,
    scope: str = "group",
    person_id: str | None = None,
    preset_id: str | None = None,
) -> bytes:
    """Render a crisp, high-DPI, zero-network PNG poster for group or personal perspective."""
    theme = DEFAULT_THEME_REGISTRY.get_theme(bundle.theme_id)
    preset = DEFAULT_THEME_REGISTRY.resolve_preset(bundle.theme_id, preset_id, scope=scope)
    pal = theme.tokens
    w, h = preset.width, preset.height

    canvas = Image.new("RGBA", (w, h), pal.bg)
    draw = ImageDraw.Draw(canvas)

    f_eyebrow = load_font(20, bold=True)
    f_title = load_font(46, bold=True)
    f_sub = load_font(22)
    f_sec = load_font(26, bold=True)
    f_kpi_val = load_font(36, bold=True)
    f_body = load_font(22)
    f_meta = load_font(18)

    margin = 56
    inner_w = w - margin * 2

    # Top accent bar
    draw.rectangle((0, 0, w, 14), fill=pal.accent)
    draw.rectangle((w - 260, 0, w, 14), fill=pal.accent_secondary)

    y = 54
    if scope == "personal":
        if person_id is not None:
            person = next(
                (p for p in bundle.personal_bundles if p.get("personId") == person_id),
                None,
            )
        else:
            person = bundle.personal_bundles[0] if bundle.personal_bundles else None
        if person is None:
            raise NotFoundError("没有可导出的成员个人视角（可能已关闭个人入口或该成员已隐藏）")
        y = _draw_personal_poster(
            canvas,
            draw,
            bundle=bundle,
            person=person,
            pal=pal,
            x=margin,
            y=y,
            w=inner_w,
            h=h,
            fonts=(f_eyebrow, f_title, f_sub, f_sec, f_kpi_val, f_body, f_meta),
        )
    else:
        y = _draw_group_poster(
            canvas,
            draw,
            bundle=bundle,
            pal=pal,
            x=margin,
            y=y,
            w=inner_w,
            h=h,
            fonts=(f_eyebrow, f_title, f_sub, f_sec, f_kpi_val, f_body, f_meta),
        )

    # Footer provenance stamp
    footer_y = h - 78
    draw.line((margin, footer_y - 14, w - margin, footer_y - 14), fill=pal.border, width=2)
    status_str = "已冻结离线快照" if bundle.frozen else "回顾工坊预览"
    if bundle.source_imports_removed:
        status_str += " · 源导入已移除"
    footer_left = f"QQ GROUP YEARBOOK · {theme.name} · {status_str}"
    draw.text((margin, footer_y), footer_left, fill=pal.muted, font=f_meta)
    footer_right = "本地离线统计生成 · 零外网依赖"
    rw = int(draw.textlength(footer_right, font=f_meta))
    draw.text((w - margin - rw, footer_y), footer_right, fill=pal.muted, font=f_meta)

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


def _draw_group_poster(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    *,
    bundle: ShareSafeBundle,
    pal: ThemePalette,
    x: int,
    y: int,
    w: int,
    h: int,
    fonts: tuple[Any, ...],
) -> int:
    f_eyebrow, f_title, f_sub, f_sec, f_kpi_val, f_body, f_meta = fonts
    ps = bundle.poster_summary or {}

    # Header badge & title
    badge_txt = f"  {bundle.period_badge}  "
    bw = int(draw.textlength(badge_txt, font=f_eyebrow)) + 16
    draw.rounded_rectangle((x, y, x + bw, y + 36), radius=18, fill=pal.badge_bg)
    draw.text((x + 8, y + 6), badge_txt, fill=pal.badge_text, font=f_eyebrow)
    y += 52

    for line in wrap_text(draw, bundle.group_title, f_title, w, max_lines=2):
        draw.text((x, y), line, fill=pal.ink, font=f_title)
        y += 58
    for line in wrap_text(draw, bundle.period_label, f_sub, w, max_lines=1):
        draw.text((x, y), line, fill=pal.muted, font=f_sub)
        y += 34
    y += 14

    # 4 KPI cards (2x2)
    kpis = [
        ("有效发言", f"{int(ps.get('validMessages', 0)):,}"),
        ("观察发言人数", f"{int(ps.get('speakerCount', 0))} 人"),
        ("活跃 / 自然日", f"{int(ps.get('activeDays', 0))} / {int(ps.get('spanCalendarDays', 0))}"),
        ("最热活跃时段", f"{int(ps.get('peakHour', 0)):02d}:00"),
    ]
    gap = 18
    kw = (w - gap) // 2
    kh = 114
    for idx, (lbl, val) in enumerate(kpis):
        col, row = idx % 2, idx // 2
        kx = x + col * (kw + gap)
        ky = y + row * (kh + gap)
        draw.rounded_rectangle(
            (kx, ky, kx + kw, ky + kh), radius=18, fill=pal.surface, outline=pal.border, width=2
        )
        draw.text((kx + 22, ky + 18), lbl, fill=pal.muted, font=f_meta)
        draw.text((kx + 22, ky + 50), val, fill=pal.accent, font=f_kpi_val)
    y += 2 * kh + gap + 28

    # Hot words pills
    words = list(ps.get("topWords") or [])[:8]
    if words:
        draw.text((x, y), "阶段高频词云", fill=pal.ink, font=f_sec)
        y += 40
        cx, cy = x, y
        for term in words:
            pill_w = int(draw.textlength(term, font=f_body)) + 32
            if cx + pill_w > x + w:
                cx = x
                cy += 48
            draw.rounded_rectangle(
                (cx, cy, cx + pill_w, cy + 38),
                radius=19,
                fill=pal.accent_soft,
                outline=pal.border,
                width=1,
            )
            draw.text((cx + 16, cy + 6), term, fill=pal.accent, font=f_body)
            cx += pill_w + 12
        y = cy + 62

    # Two-column section: Top Speakers + Core Pairs
    speakers = list(ps.get("topSpeakers") or [])[:4]
    pairs = list(ps.get("topPairs") or [])[:4]
    if speakers or pairs:
        col_w = (w - gap) // 2
        box_h = 248
        draw.rounded_rectangle(
            (x, y, x + col_w, y + box_h), radius=18, fill=pal.surface, outline=pal.border, width=2
        )
        draw.text((x + 20, y + 18), "活跃发言排行", fill=pal.ink, font=f_sec)
        sy = y + 60
        for idx, sp in enumerate(speakers, start=1):
            label = f"#{idx}  {sp.get('name', '')}"
            val = f"{int(sp.get('count', 0)):,}"
            wrapped = wrap_text(draw, label, f_body, col_w - 120, max_lines=1)
            draw.text((x + 20, sy), wrapped[0] if wrapped else label, fill=pal.ink, font=f_body)
            vw = int(draw.textlength(val, font=f_body))
            draw.text((x + col_w - 20 - vw, sy), val, fill=pal.accent, font=f_body)
            sy += 42

        px = x + col_w + gap
        draw.rounded_rectangle(
            (px, y, px + col_w, y + box_h),
            radius=18,
            fill=pal.surface,
            outline=pal.border,
            width=2,
        )
        draw.text((px + 20, y + 18), "高频互动搭档", fill=pal.ink, font=f_sec)
        py = y + 60
        for idx, pr in enumerate(pairs, start=1):
            label = f"#{idx}  {pr.get('label', '')}"
            val = f"{int(pr.get('count', 0))}"
            wrapped = wrap_text(draw, label, f_body, col_w - 90, max_lines=1)
            draw.text((px + 20, py), wrapped[0] if wrapped else label, fill=pal.ink, font=f_body)
            vw = int(draw.textlength(val, font=f_body))
            draw.text((px + col_w - 20 - vw, py), val, fill=pal.accent_secondary, font=f_body)
            py += 42
        y += box_h + 28

    y = draw_ai_card(
        draw,
        list(ps.get("aiLines") or []),
        x=x,
        y=y,
        width=w,
        bottom=h - 100,
        pal=pal,
        f_body=f_body,
        f_meta=f_meta,
    )

    # Embedded top stickers row (real images when enabled, graceful placeholders otherwise)
    stickers = list(ps.get("topStickers") or [])
    if stickers and y + 290 < h - 100:
        draw.text((x, y), "热门表情包墙", fill=pal.ink, font=f_sec)
        y += 40
        y = draw_sticker_row(canvas, draw, stickers, x=x, y=y, width=w, pal=pal, f_meta=f_meta)

    # Epilogue / highlights card if space permits
    if bundle.epilogue and y + 110 < h - 90:
        draw.rounded_rectangle(
            (x, y, x + w, min(h - 104, y + 132)),
            radius=18,
            fill=pal.surface,
            outline=pal.border,
            width=2,
        )
        ey = y + 22
        for line in wrap_text(draw, bundle.epilogue, f_body, w - 44, max_lines=3):
            draw.text((x + 22, ey), line, fill=pal.muted, font=f_body)
            ey += 34
        y = ey + 16
    return y


def _draw_personal_poster(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    *,
    bundle: ShareSafeBundle,
    person: dict[str, Any],
    pal: ThemePalette,
    x: int,
    y: int,
    w: int,
    h: int,
    fonts: tuple[Any, ...],
) -> int:
    f_eyebrow, f_title, f_sub, f_sec, f_kpi_val, f_body, f_meta = fonts

    badge_txt = f"  个人专属回顾 · {bundle.period_badge}  "
    bw = int(draw.textlength(badge_txt, font=f_eyebrow)) + 16
    draw.rounded_rectangle((x, y, x + bw, y + 36), radius=18, fill=pal.badge_bg)
    draw.text((x + 8, y + 6), badge_txt, fill=pal.badge_text, font=f_eyebrow)
    y += 54

    display_name = str(person.get("displayName", "群友"))
    for line in wrap_text(draw, display_name, f_title, w, max_lines=1):
        draw.text((x, y), line, fill=pal.ink, font=f_title)
        y += 58

    title_snap = person.get("titleSnapshot")
    sub_line = f"{bundle.group_title} · {bundle.period_label}"
    if title_snap:
        sub_line = f"头衔快照：{title_snap}  ｜  {sub_line}"
    for line in wrap_text(draw, sub_line, f_sub, w, max_lines=2):
        draw.text((x, y), line, fill=pal.muted, font=f_sub)
        y += 34
    y += 14

    # Personal 4 KPI cards
    kpis = [
        ("有效发言", f"{int(person.get('validMessageCount', 0)):,}"),
        ("群内排名", f"#{int(person.get('rank', 0))}"),
        (
            "活跃 / 最长连签",
            f"{int(person.get('activeDays', 0))}天 / {int(person.get('longestStreakDays', 0))}天",
        ),
        ("常出没时段", f"{int(person.get('peakHour', 0)):02d}:00"),
    ]
    gap = 18
    kw = (w - gap) // 2
    kh = 114
    for idx, (lbl, val) in enumerate(kpis):
        col, row = idx % 2, idx // 2
        kx = x + col * (kw + gap)
        ky = y + row * (kh + gap)
        draw.rounded_rectangle(
            (kx, ky, kx + kw, ky + kh), radius=18, fill=pal.surface, outline=pal.border, width=2
        )
        draw.text((kx + 22, ky + 18), lbl, fill=pal.muted, font=f_meta)
        draw.text((kx + 22, ky + 50), val, fill=pal.accent, font=f_kpi_val)
    y += 2 * kh + gap + 26

    # Behavior 4-letter card (de-psychometric)
    beh = person.get("behaviorCard")
    if isinstance(beh, dict) and beh.get("code"):
        box_h = 186
        draw.rounded_rectangle(
            (x, y, x + w, y + box_h), radius=18, fill=pal.surface, outline=pal.accent, width=2
        )
        draw.text(
            (x + 24, y + 18),
            "群聊行为四字母卡（趣味互动偏好 · 非心理测评）",
            fill=pal.muted,
            font=f_meta,
        )
        draw.text((x + 24, y + 52), str(beh["code"]), fill=pal.accent, font=f_title)
        axes_desc = "  ·  ".join(
            f"{a.get('title', '')}:{a.get('letter', '')}" for a in (beh.get("axes") or [])
        )
        for idx_l, line in enumerate(wrap_text(draw, axes_desc, f_body, w - 48, max_lines=2)):
            draw.text((x + 24, y + 114 + idx_l * 30), line, fill=pal.ink, font=f_body)
        y += box_h + 24

    # Personal vocabulary fingerprint + top partner
    words = list(person.get("topWords") or [])
    partner = person.get("topPartner")
    if words or partner:
        box_h = 148
        draw.rounded_rectangle(
            (x, y, x + w, y + box_h), radius=18, fill=pal.surface, outline=pal.border, width=2
        )
        word_str = " / ".join(words) if words else "样本量未达个人词汇指纹门槛"
        draw.text((x + 24, y + 18), "个人专属高频词", fill=pal.muted, font=f_meta)
        for line in wrap_text(draw, word_str, f_body, w - 48, max_lines=1):
            draw.text((x + 24, y + 48), line, fill=pal.ink, font=f_body)
        partner_str = f"最亲密互动搭档：{partner}" if partner else "暂无公开互动搭档记录"
        draw.text((x + 24, y + 96), partner_str, fill=pal.accent_secondary, font=f_body)
        y += box_h + 24

    y = draw_ai_card(
        draw,
        list(person.get("aiLines") or []),
        x=x,
        y=y,
        width=w,
        bottom=h - 95,
        pal=pal,
        f_body=f_body,
        f_meta=f_meta,
    )

    # Personal top stickers
    stickers = list(person.get("topStickers") or [])
    if stickers and y + 260 < h - 95:
        draw.text((x, y), "常用表情包", fill=pal.ink, font=f_sec)
        y += 40
        y = draw_sticker_row(canvas, draw, stickers, x=x, y=y, width=w, pal=pal, f_meta=f_meta)

    epilogue = str(person.get("epilogue") or "")
    if epilogue and y + 70 < h - 90:
        for line in wrap_text(draw, epilogue, f_body, w, max_lines=2):
            draw.text((x, y), line, fill=pal.muted, font=f_body)
            y += 32
    return y
