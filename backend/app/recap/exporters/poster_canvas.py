"""Font, text, sticker, and AI-copy drawing helpers for the PNG poster renderer."""

from __future__ import annotations

import base64
import io
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.domain.recap_models import ThemePalette

_CJK_FONT_CANDIDATES: tuple[str, ...] = (
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "C:/Windows/Fonts/msyh.ttc",
)

_CJK_BOLD_CANDIDATES: tuple[str, ...] = (
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
)


def load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _CJK_BOLD_CANDIDATES if bold else _CJK_FONT_CANDIDATES
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


_NO_LINE_START = frozenset("）)】》」』，。！？；：、·.,!?;:]}")
_NO_LINE_END = frozenset("（(【《「『[{")


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    *,
    max_lines: int = 3,
) -> list[str]:
    """CJK kinsoku-aware text wrapper preventing orphan closing punctuation and overflow."""
    cleaned = " ".join(text.replace("↔", "×").strip().split())
    if not cleaned:
        return []
    lines: list[str] = []
    cur = ""
    idx = 0
    n = len(cleaned)
    while idx < n:
        ch = cleaned[idx]
        trial = cur + ch
        if draw.textlength(trial, font=font) <= max_width or not cur:
            cur = trial
            idx += 1
        else:
            # CJK kinsoku: avoid orphan closing punct at line start or opening at line end
            need_carry = len(cur) > 1 and (
                (ch in _NO_LINE_START and not cur[-1].isspace()) or cur[-1] in _NO_LINE_END
            )
            if need_carry:
                carry = cur[-1]
                cur = cur[:-1]
                lines.append(cur.rstrip())
                cur = carry + ch
            else:
                lines.append(cur.rstrip())
                cur = ch.lstrip()
            idx += 1
            if len(lines) >= max_lines - 1:
                break
    if idx < n:
        cur += cleaned[idx:]
    if cur:
        rem = cur.strip()
        if draw.textlength(rem, font=font) > max_width:
            while rem and draw.textlength(rem + "…", font=font) > max_width:
                rem = rem[:-1]
            rem = (rem or cur[:1]) + "…"
        lines.append(rem)
    return lines[:max_lines]


def decode_sticker_image(data_uri: str | None) -> Image.Image | None:
    if not data_uri or ";base64," not in data_uri:
        return None
    try:
        raw = base64.b64decode(data_uri.split(";base64,", 1)[1])
        img = Image.open(io.BytesIO(raw))
        return img.convert("RGBA")
    except Exception:
        return None


def draw_sticker_row(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    stickers: Sequence[dict[str, Any]],
    *,
    x: int,
    y: int,
    width: int,
    pal: ThemePalette,
    f_meta: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_count: int = 4,
) -> int:
    """Render embedded sticker thumbnails (or graceful placeholders) in an even row."""
    shown = list(stickers)[:max_count]
    if not shown:
        return y
    gap = 18
    tile_w = (width - gap * (max_count - 1)) // max_count
    tile_h = tile_w + 34
    for idx, st in enumerate(shown):
        tx = x + idx * (tile_w + gap)
        draw.rounded_rectangle(
            (tx, y, tx + tile_w, y + tile_h),
            radius=16,
            fill=pal.surface_alt,
            outline=pal.border,
            width=2,
        )
        img = decode_sticker_image(st.get("dataUri"))
        pad = 12
        box = tile_w - pad * 2
        if img is not None:
            img.thumbnail((box, box), Image.Resampling.LANCZOS)
            px = tx + (tile_w - img.width) // 2
            py = y + pad + (box - img.height) // 2
            canvas.paste(img, (px, py), img)
        else:
            ph_lines = wrap_text(draw, "缺图占位", f_meta, box, max_lines=1)
            if ph_lines:
                tw = int(draw.textlength(ph_lines[0], font=f_meta))
                draw.text(
                    (tx + (tile_w - tw) // 2, y + tile_w // 2 - 10),
                    ph_lines[0],
                    fill=pal.muted,
                    font=f_meta,
                )
        cnt_lbl = f"#{idx + 1} · {int(st.get('count', 0))} 次"
        cw = int(draw.textlength(cnt_lbl, font=f_meta))
        draw.text(
            (tx + (tile_w - cw) // 2, y + tile_w + 6),
            cnt_lbl,
            fill=pal.ink,
            font=f_meta,
        )
    return y + tile_h + 24


def draw_ai_card(
    draw: ImageDraw.ImageDraw,
    lines: Sequence[str],
    *,
    x: int,
    y: int,
    width: int,
    bottom: int,
    pal: ThemePalette,
    f_body: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    f_meta: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> int:
    """Draw verified AI copy in its own labelled box, clearly apart from recorded facts."""
    wrapped = wrap_text(draw, " ".join(lines), f_body, width - 56, max_lines=3)
    height = 58 + 32 * len(wrapped)
    if not wrapped or y + height > bottom:
        return y
    draw.rounded_rectangle((x, y, x + width, y + height), radius=18, fill=pal.surface_alt)
    draw.rectangle((x, y + 18, x + 6, y + height - 18), fill=pal.accent_secondary)
    draw.text((x + 28, y + 16), "AI 解读 · 非统计事实", fill=pal.accent_secondary, font=f_meta)
    for i, line in enumerate(wrapped):
        draw.text((x + 28, y + 46 + i * 32), line, fill=pal.ink, font=f_body)
    return y + height + 22
