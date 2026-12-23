"""Self-contained offline HTML report exporter with strict XSS escaping and CSP."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from app.domain.contracts import ShareSafeBundle
from app.domain.enums import EvidenceTier

#: Also in `recap-renderer/src/project.ts`, which draws the full closing strip.
PROJECT_REPO_URL = "https://github.com/Kningc/qq-group-yearbook"
PROJECT_PAGE_URL = "https://kningc.com/projects/qq-group-yearbook"

_CSP_SINGLEFILE = (
    '<meta http-equiv="Content-Security-Policy" '
    "content=\"default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src data:;\">"
)

_CSP_STATIC_SITE = (
    '<meta http-equiv="Content-Security-Policy" '
    "content=\"default-src 'none'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data:;\">"
)


def safe_json_for_script_tag(payload: dict[str, Any]) -> str:
    """Serialize JSON safely for embedding inside `<script type="application/json">`."""
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def bundle_to_camel_payload(
    bundle: ShareSafeBundle,
    *,
    initial_view: str = "group",
    initial_person_id: str | None = None,
) -> dict[str, Any]:
    """Convert ShareSafeBundle into the camelCase `SceneBundle` contract for `recap-renderer`."""
    if bundle.schema_version == "1.0.0":
        return {
            "schemaVersion": bundle.schema_version,
            "themeId": bundle.theme_id,
            "groupTitle": bundle.group_title,
            "periodLabel": bundle.period_label,
            "frozen": bundle.frozen,
            "cards": bundle.cards,
            "privacyWarnings": bundle.privacy_warnings,
        }
    payload: dict[str, Any] = {
        "schemaVersion": bundle.schema_version,
        "planId": bundle.plan_id,
        "themeId": bundle.theme_id,
        "groupTitle": bundle.group_title,
        "subtitle": bundle.subtitle,
        "epilogue": bundle.epilogue,
        "periodLabel": bundle.period_label,
        "periodMode": bundle.period_mode,
        "periodBadge": bundle.period_badge,
        "status": bundle.status,
        "frozen": bundle.frozen,
        "sourceImportsRemoved": bundle.source_imports_removed,
        "versionPins": bundle.version_pins,
        "privacyOptions": bundle.privacy_options,
        "cards": bundle.cards,
        "personalBundles": bundle.personal_bundles,
        "pinnedHighlights": bundle.pinned_highlights,
        "embeddedAssets": bundle.embedded_assets,
        "embeddedAssetBytes": bundle.embedded_asset_bytes,
        "privacyWarnings": bundle.privacy_warnings,
        "manualCopyWarnings": bundle.manual_copy_warnings,
        "aiReviewFlags": bundle.ai_review_flags,
        "aiSections": bundle.ai_sections,
        "showContents": bundle.show_contents,
        "showPersonalContents": bundle.show_personal_contents,
        "initialView": initial_view,
    }
    if initial_person_id is not None:
        payload["initialPersonId"] = initial_person_id
    return payload


def default_runtime_template_path() -> Path:
    return (
        Path(__file__).resolve().parents[4]
        / "frontend"
        / "apps"
        / "report-runtime"
        / "dist"
        / "index.html"
    )


def inject_bundle_into_runtime_html(
    tpl: str,
    camel_data: dict[str, Any],
    *,
    page_title: str,
    csp_meta: str = _CSP_SINGLEFILE,
) -> str:
    """Inject a safely escaped SceneBundle payload and CSP meta into report-runtime HTML."""
    safe_json = safe_json_for_script_tag(camel_data)
    escaped_title = html.escape(page_title, quote=True)
    data_script = f'<script id="recap-data" type="application/json">{safe_json}</script>'

    out = tpl
    if "<title>" in out and "</title>" in out:
        start = out.index("<title>")
        end = out.index("</title>") + len("</title>")
        out = f"{out[:start]}<title>{escaped_title}</title>{out[end:]}"
    if "Content-Security-Policy" not in out and "</head>" in out:
        out = out.replace("</head>", f"  {csp_meta}\n</head>", 1)
    if '<div id="app"></div>' in out:
        out = out.replace('<div id="app"></div>', f'{data_script}\n    <div id="app"></div>', 1)
    elif "</body>" in out:
        out = out.replace("</body>", f"{data_script}\n</body>", 1)
    return out


def render_offline_html(
    bundle: ShareSafeBundle,
    *,
    runtime_html_path: Path | None = None,
    initial_view: str = "group",
    initial_person_id: str | None = None,
    static_site_csp: bool = False,
) -> str:
    """Render a zero-network, double-click-openable offline HTML document."""
    camel_data = bundle_to_camel_payload(
        bundle,
        initial_view=initial_view,
        initial_person_id=initial_person_id,
    )
    page_title = bundle.group_title
    if bundle.period_badge not in page_title:
        page_title = f"{page_title} · {bundle.period_badge}"
    if initial_view == "personal" and initial_person_id:
        match = next(
            (p for p in bundle.personal_bundles if p.get("personId") == initial_person_id),
            None,
        )
        if match:
            page_title = f"{match.get('displayName', '成员')} · {bundle.group_title}"

    csp_meta = _CSP_STATIC_SITE if static_site_csp else _CSP_SINGLEFILE
    tpl_path = runtime_html_path or default_runtime_template_path()
    if tpl_path.is_file():
        tpl = tpl_path.read_text(encoding="utf-8")
        return inject_bundle_into_runtime_html(
            tpl,
            camel_data,
            page_title=page_title,
            csp_meta=csp_meta,
        )

    return _render_clean_fallback_html(
        bundle,
        camel_data=camel_data,
        page_title=page_title,
        csp_meta=csp_meta,
    )


def _render_clean_fallback_html(
    bundle: ShareSafeBundle,
    *,
    camel_data: dict[str, Any],
    page_title: str,
    csp_meta: str,
) -> str:
    """Fallback self-contained HTML used only if report-runtime dist has not been built yet."""
    safe_json = safe_json_for_script_tag(camel_data)
    escaped_title = html.escape(page_title, quote=True)
    data_script = f'<script id="recap-data" type="application/json">{safe_json}</script>'

    cards_html: list[str] = []
    for card in bundle.cards:
        c_title = html.escape(str(card.get("title", "")))
        c_summary = html.escape(str(card.get("summaryText", "")))
        c_avail = html.escape(str(card.get("availability", "OK")))
        if c_avail not in ("OK", "VALID_ZERO"):
            continue
        kpi_parts = [
            f'<div class="kpi"><span class="kpi-label">'
            f"{html.escape(str(k.get('label', '')))}</span>"
            f'<strong class="kpi-value">{html.escape(str(k.get("value", "")))}</strong></div>'
            for k in (card.get("kpis") or [])
        ]
        rank_parts = [
            f"<li>"
            f"<strong>{html.escape(str(r.get('label', '')))}</strong> — "
            f"{html.escape(str(r.get('value', '')))} "
            f"<small>{html.escape(str(r.get('extra', '')))}</small></li>"
            for r in (card.get("rankings") or [])
        ]
        kpi_block = f'<div class="kpis">{"".join(kpi_parts)}</div>' if kpi_parts else ""
        rank_block = f'<ol class="ranks">{"".join(rank_parts)}</ol>' if rank_parts else ""
        cards_html.append(
            f'<article class="card" data-availability="{c_avail}">'
            f"<h2>{c_title}</h2><p>{c_summary}</p>{kpi_block}{rank_block}</article>"
        )
    for section in bundle.ai_sections:
        creative = section.get("tier") == EvidenceTier.AI_CREATIVE.value
        lines = "".join(
            f"<p>{html.escape(str(x['speaker']))}：{html.escape(str(x['text']))}</p>"
            for x in section.get("lines") or []
        )
        cards_html.append(
            f'<article class="card"><small>{"创作" if creative else "解读"} '
            f'<span class="ai">AI</span></small>'
            f"<h2>{html.escape(str(section.get('title', '')))}</h2>"
            f"<p>{html.escape(str(section.get('text', '')))}</p>{lines}</article>"
        )

    return (
        "<!doctype html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '  <meta charset="UTF-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f"  {csp_meta}\n"
        f"  <title>{escaped_title}</title>\n"
        "  <style>"
        "body{font-family:system-ui,-apple-system,sans-serif;background:#f6f1e7;color:#1f1b16;"
        "max-width:960px;margin:0 auto;padding:32px 20px;line-height:1.6}"
        "header{border-bottom:2px solid #dfd5c3;padding-bottom:16px;margin-bottom:24px}"
        ".card{background:#fffdf8;border:1px solid #dfd5c3;border-radius:12px;padding:20px;"
        "margin-bottom:18px;box-shadow:0 2px 6px rgba(0,0,0,.04)}"
        ".kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:12px}"
        ".kpi{background:#f6f1e7;border:1px solid #dfd5c3;border-radius:8px;padding:10px}"
        ".kpi-label{display:block;font-size:12px;color:#6c6257}.kpi-value{font-size:18px}"
        ".ai{padding:0 4px;border:1px solid;border-radius:4px;color:#6c6257;opacity:.55}"
        ".ranks{padding-left:20px;margin-top:12px}.ranks li{margin:4px 0}"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"  {data_script}\n"
        "  <main>\n"
        "    <header>\n"
        f"      <h1>{html.escape(bundle.group_title)}</h1>\n"
        f"      <p>{html.escape(bundle.period_label)}</p>\n"
        "    </header>\n"
        f"    {''.join(cards_html)}\n"
        "  </main>\n"
        f'  <footer><p><a href="{PROJECT_PAGE_URL}">生成同款报告</a> · '
        f'<a href="{PROJECT_REPO_URL}">GitHub</a></p>'
        "<p>本项目与腾讯及 QQ 无关。统计可能存在误差，仅供娱乐。"
        "报告内容由制作者负责，转发前请征得相关成员同意。</p></footer>\n"
        "</body>\n"
        "</html>\n"
    )
