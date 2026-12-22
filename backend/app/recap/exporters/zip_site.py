"""Deployable offline static-site ZIP exporter (zero path traversal, no hidden personal pages)."""

from __future__ import annotations

import base64
import html
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from app.domain.contracts import ShareSafeBundle
from app.domain.errors import PathTraversalError
from app.recap.exporters.html import bundle_to_camel_payload, render_offline_html

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_DATA_URI_RE = re.compile(r"^data:image/([a-z0-9+.-]+);base64,(.+)$", re.IGNORECASE)


def _validate_zip_entry(entry_path: str) -> str:
    """Strictly validate relative POSIX ZIP entry path to prevent Zip Slip / traversal."""
    normalized = entry_path.replace("\\", "/")
    if not normalized or normalized.startswith("/") or ".." in normalized.split("/"):
        raise PathTraversalError(f"Unsafe ZIP entry path rejected: {entry_path}")
    for seg in normalized.split("/"):
        if not seg or not _SAFE_SEGMENT_RE.match(seg):
            raise PathTraversalError(f"Unsafe ZIP path segment rejected: {entry_path}")
    return normalized


def _decode_data_uri(data_uri: str) -> tuple[str, bytes] | None:
    match = _DATA_URI_RE.match(data_uri.strip())
    if not match:
        return None
    subtype = match.group(1).lower()
    ext = "webp" if subtype == "webp" else ("png" if subtype == "png" else "jpg")
    try:
        return ext, base64.b64decode(match.group(2))
    except Exception:
        return None


def _render_members_directory_html(bundle: ShareSafeBundle) -> str:
    """Render an offline static member index page linking only to visible member pages."""
    title = html.escape(f"{bundle.group_title} · 成员个人回顾目录", quote=True)
    items: list[str] = []
    for p in bundle.personal_bundles:
        pid = str(p.get("personId", ""))
        if not pid or not _SAFE_SEGMENT_RE.match(pid):
            continue
        name = html.escape(str(p.get("displayName", pid)))
        cnt = int(p.get("validMessageCount", 0))
        days = int(p.get("activeDays", 0))
        code = html.escape(str(p.get("behaviorCode") or ""))
        badge = f' <span class="badge">{code}</span>' if code else ""
        items.append(
            f'<li><a href="./{html.escape(pid, quote=True)}.html">'
            f"<strong>{name}</strong>{badge}"
            f"<span>{cnt:,} 条发言 · {days} 活跃日</span></a></li>"
        )

    return (
        "<!doctype html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '  <meta charset="UTF-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        '  <meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:;\">\n"
        f"  <title>{title}</title>\n"
        "  <style>"
        "body{font-family:-apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;"
        "background:#f6f1e7;color:#1f1b16;max-width:860px;margin:0 auto;padding:32px 20px}"
        "a.back{color:#0f6d63;text-decoration:none;font-size:14px;font-weight:600}"
        "h1{margin:12px 0 6px;font-size:24px}"
        "p.sub{color:#6c6257;margin:0 0 22px;font-size:14px}"
        "ul{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px}"
        "li a{display:flex;flex-direction:column;gap:6px;padding:16px;background:#fffdf8;"
        "border:1px solid #dfd5c3;border-radius:12px;text-decoration:none;color:inherit}"
        "li a:hover{border-color:#0f6d63}"
        "li span{font-size:12px;color:#6c6257}"
        ".badge{display:inline-block;margin-left:6px;padding:1px 7px;border-radius:999px;"
        "background:#dff2ee;color:#0f6d63;font-size:11px;font-weight:700}"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        '  <a class="back" href="../index.html">← 返回群聊主回顾</a>\n'
        f"  <h1>{html.escape(bundle.group_title)} · 成员个人回顾</h1>\n"
        f'  <p class="sub">{html.escape(bundle.period_label)}（已隐藏成员不生成个人页面）</p>\n'
        f"  <ul>{''.join(items)}</ul>\n"
        "</body>\n"
        "</html>\n"
    )


def build_static_site_zip(
    bundle: ShareSafeBundle,
    *,
    runtime_html_path: Path | None = None,
) -> bytes:
    """Package a zero-network, static-hostable offline ZIP archive from a ShareSafeBundle."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:

        def _write_text(path: str, text: str) -> None:
            safe_path = _validate_zip_entry(path)
            zf.writestr(safe_path, text.encode("utf-8"))

        def _write_bytes(path: str, raw: bytes) -> None:
            safe_path = _validate_zip_entry(path)
            zf.writestr(safe_path, raw)

        # 1. Group main page (same-source recap-renderer singlefile runtime)
        index_html = render_offline_html(
            bundle,
            runtime_html_path=runtime_html_path,
            initial_view="group",
            static_site_csp=True,
        )
        _write_text("index.html", index_html)

        # 2. Extract embedded sticker thumbnails into assets/stickers/ & build manifest
        asset_index: dict[str, str] = {}
        for md5, data_uri in sorted(bundle.embedded_assets.items()):
            decoded = _decode_data_uri(data_uri)
            if decoded is None:
                continue
            ext, raw_bytes = decoded
            rel_asset = f"assets/stickers/{md5.lower()}.{ext}"
            _write_bytes(rel_asset, raw_bytes)
            asset_index[md5.lower()] = rel_asset

        # 3. Clean data/bundle.json (redacted data contract + local asset index)
        camel_payload: dict[str, Any] = bundle_to_camel_payload(bundle)
        camel_payload["staticAssetFiles"] = asset_index
        _write_text(
            "data/bundle.json",
            json.dumps(camel_payload, ensure_ascii=False, indent=2) + "\n",
        )

        # 4. Member personal pages (strictly ONLY for visible members in personal_bundles!)
        if bundle.personal_bundles:
            _write_text("members/index.html", _render_members_directory_html(bundle))
            for person in bundle.personal_bundles:
                pid = str(person.get("personId", "")).strip()
                if not pid:
                    continue
                personal_html = render_offline_html(
                    bundle,
                    runtime_html_path=runtime_html_path,
                    initial_view="personal",
                    initial_person_id=pid,
                    static_site_csp=True,
                )
                _write_text(f"members/{pid}.html", personal_html)

        # 5. Offline deployment & privacy readme
        readme = (
            f"{bundle.group_title} ({bundle.period_badge})\n"
            f"覆盖区间：{bundle.period_label}\n"
            f"主题：{bundle.theme_id} | 状态：{'已冻结快照' if bundle.frozen else '编辑中预览'}\n\n"
            "使用方式：\n"
            "1. 直接双击 index.html 即可在无网环境下打开完整交互式群聊回顾。\n"
            "2. 也可将整个解压目录上传至任意静态托管服务"
            "（GitHub Pages / Cloudflare Pages / Nginx）。\n"
            "3. 隐私保障：本静态包仅包含白名单聚合指标，"
            "不含备注、QQ 号、UID、宿主机路径及已隐藏成员个人页。\n"
        )
        _write_text("README.txt", readme)

    return buf.getvalue()
