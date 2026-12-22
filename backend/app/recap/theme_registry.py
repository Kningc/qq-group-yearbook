"""Declarative theme manifest registry and validator for Recap Studio."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.domain.errors import DomainError
from app.domain.recap_models import ThemeManifest, ThemePalette, ThemePosterPreset

_PREFERRED_ORDER: tuple[str, ...] = ("yearbook", "editorial", "neon")


def default_themes_dir() -> Path:
    """Single-source declarative theme manifests shared with frontend recap-renderer."""
    return (
        Path(__file__).resolve().parents[3]
        / "frontend"
        / "packages"
        / "recap-renderer"
        / "src"
        / "themes"
    )


def validate_theme_manifest(raw: dict[str, Any]) -> ThemeManifest:
    """Validate and normalize a declarative theme manifest dictionary."""
    try:
        tokens = ThemePalette.model_validate(raw["tokens"])
        presets = tuple(ThemePosterPreset.model_validate(p) for p in raw.get("poster_presets", []))
        manifest = ThemeManifest(
            id=str(raw["id"]).strip(),
            name=str(raw["name"]).strip(),
            description=str(raw.get("description", "")).strip(),
            version=str(raw.get("version", "1.0.0")).strip(),
            tone=str(raw.get("tone", "neutral")).strip(),
            metric_slots=tuple(str(s) for s in raw.get("metric_slots", [])),
            ai_slots=tuple(str(s) for s in raw.get("ai_slots", [])),
            group_scenes=tuple(str(s) for s in raw.get("group_scenes", [])),
            personal_scenes=tuple(str(s) for s in raw.get("personal_scenes", [])),
            poster_presets=presets,
            tokens=tokens,
        )
    except Exception as exc:
        raise DomainError(f"Invalid theme manifest: {exc}") from exc

    if not manifest.id or not manifest.name:
        raise DomainError("Theme manifest must declare non-empty id and name")
    if not manifest.group_scenes or not manifest.personal_scenes:
        raise DomainError(f"Theme '{manifest.id}' must declare both group and personal scenes")
    if not manifest.poster_presets:
        raise DomainError(f"Theme '{manifest.id}' must declare at least one poster preset")
    return manifest


def load_theme_manifests_from_dir(themes_dir: Path | None = None) -> tuple[ThemeManifest, ...]:
    """Load and validate all `*/manifest.json` files from the shared themes directory."""
    root = themes_dir or default_themes_dir()
    if not root.is_dir():
        raise DomainError(f"Theme manifests directory not found: {root}")
    found: dict[str, ThemeManifest] = {}
    for manifest_file in sorted(root.glob("*/manifest.json")):
        try:
            raw = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception as exc:
            raise DomainError(f"Failed to parse {manifest_file}: {exc}") from exc
        if not isinstance(raw, dict):
            raise DomainError(f"Theme manifest must be a JSON object: {manifest_file}")
        manifest = validate_theme_manifest(raw)
        if manifest.id in found:
            raise DomainError(f"Duplicate theme id '{manifest.id}' in {manifest_file}")
        found[manifest.id] = manifest
    if not found:
        raise DomainError(f"No theme manifests found in {root}")
    ordered: list[ThemeManifest] = []
    for tid in _PREFERRED_ORDER:
        if tid in found:
            ordered.append(found.pop(tid))
    for tid in sorted(found):
        ordered.append(found[tid])
    return tuple(ordered)


class ThemeRegistry:
    """Validated declarative theme registry for Recap Studio & offline renderers."""

    def __init__(
        self,
        manifests: tuple[ThemeManifest, ...] | None = None,
        *,
        themes_dir: Path | None = None,
    ) -> None:
        loaded = manifests or load_theme_manifests_from_dir(themes_dir)
        self._by_id: dict[str, ThemeManifest] = {}
        for m in loaded:
            if m.id in self._by_id:
                raise DomainError(f"Duplicate theme id: {m.id}")
            self._by_id[m.id] = m

    def list_themes(self) -> list[ThemeManifest]:
        return list(self._by_id.values())

    def get_theme(self, theme_id: str) -> ThemeManifest:
        theme = self._by_id.get(theme_id)
        if theme is None:
            raise DomainError(f"Unknown theme_id: {theme_id}")
        return theme

    def has_theme(self, theme_id: str) -> bool:
        return theme_id in self._by_id

    def resolve_preset(
        self, theme_id: str, preset_id: str | None, *, scope: str
    ) -> ThemePosterPreset:
        theme = self.get_theme(theme_id)
        if preset_id:
            for p in theme.poster_presets:
                if p.id == preset_id:
                    return p
            raise DomainError(f"Unknown poster preset '{preset_id}' for theme '{theme_id}'")
        default_id = "personal-card" if scope == "personal" else "group-card"
        for p in theme.poster_presets:
            if p.id == default_id:
                return p
        return theme.poster_presets[0]


DEFAULT_THEME_REGISTRY = ThemeRegistry()
