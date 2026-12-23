"""Domain value objects for Recap Studio (Plan, 9-item Version Pins, Theme Manifest)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from app.domain.ai_models import AiSection
from app.domain.enums import AvailabilityStatus, InteractionScope, SnapshotStatus
from app.domain.ids import DatasetId, GroupId, PlanId, SnapshotId


class RecapVersionPins(BaseModel):
    """Exact 9-item version fingerprint persisted with every editing/frozen recap snapshot."""

    model_config = ConfigDict(frozen=True)

    dataset_scope_hash: str
    import_ids: tuple[str, ...] = ()
    algorithm_version: str = "3.0.0"
    lexicon_version: int = 1
    bot_roster_version: int = 1
    timezone: str = "Asia/Shanghai"
    filter_preset: dict[str, Any] = Field(default_factory=dict)
    ai_artifact_version: str = "none"
    theme_plan_version: str = "yearbook@1"


class RecapBlockConfig(BaseModel):
    """One part of a chapter: shown or not, and which of its candidates."""

    model_config = ConfigDict(frozen=True)

    enabled: bool = True
    #: Keys of the candidates the user chose; None follows the ranking, empty shows none.
    picks: tuple[str, ...] | None = None
    #: How many entries of a people ranking to show; None is the default length.
    limit: int | None = None


class RecapPersonalCard(BaseModel):
    """Switches of one personal chapter. They apply to every member's page."""

    model_config = ConfigDict(frozen=True)

    enabled: bool = True
    blocks: dict[str, RecapBlockConfig] = Field(default_factory=dict)


class RecapPersonalWords(BaseModel):
    """Words written for one member's page, by the AI or by hand."""

    model_config = ConfigDict(frozen=True)

    #: Chapter id -> opening line.
    quips: dict[str, str] = Field(default_factory=dict)
    #: Word -> comment on how this member uses it.
    remarks: dict[str, str] = Field(default_factory=dict)
    #: Last words of the page; empty for the usual thanks.
    epilogue: str = ""


class RecapPersonalConfig(BaseModel):
    """Layout shared by all personal pages, plus what each page shows of its own member."""

    model_config = ConfigDict(frozen=True)

    cards: dict[str, RecapPersonalCard] = Field(default_factory=dict)
    #: member_key -> "card/block" -> chosen candidate keys. Never copied into a shared bundle.
    picks: dict[str, dict[str, tuple[str, ...]]] = Field(default_factory=dict)
    #: member_key -> words on their page.
    words: dict[str, RecapPersonalWords] = Field(default_factory=dict)
    show_contents: bool = True


class RecapModuleConfig(BaseModel):
    """Single scene chapter configuration inside a RecapPlan."""

    model_config = ConfigDict(frozen=True)

    id: str
    enabled: bool = True
    title: str
    subtitle: str = ""
    note: str = ""
    ai_copy: str = ""
    availability: AvailabilityStatus = AvailabilityStatus.OK
    auto_omitted: bool = False
    omit_reason: str | None = None
    blocks: dict[str, RecapBlockConfig] = Field(default_factory=dict)


class RecapPrivacyOptions(BaseModel):
    """Share redaction & media embedding controls configured on a RecapPlan."""

    model_config = ConfigDict(frozen=True)

    anonymous_mode: bool = False
    enable_personal_views: bool = True
    embed_stickers: bool = True
    sticker_max_px: int = 192
    embed_max_total_bytes: int = 1_500_000
    allow_selected_quotes: bool = True
    interaction_scope: InteractionScope = InteractionScope.ALL


class RecapAiContent(BaseModel):
    """AI copy that belongs to one report, and its independent display switches."""

    model_config = ConfigDict(frozen=True)

    #: Awards, the fictional scene, and copy attached by older versions.
    sections: tuple[AiSection, ...] = ()
    #: Titles, stories, and comments taken over from the pages.
    show_page_words: bool = True
    #: Copy attached by older versions. Their switch says nothing about the words of the pages.
    show_interpretation: bool = True
    show_awards: bool = True
    show_theatre: bool = True


class RecapPlan(BaseModel):
    """Persistent Recap Studio plan supporting dual editing/frozen lifecycle."""

    model_config = ConfigDict(frozen=True)

    plan_id: PlanId
    group_id: GroupId
    dataset_id: DatasetId | None = None
    snapshot_id: SnapshotId | None = None
    title: str
    subtitle: str = ""
    epilogue: str = ""
    period_mode: str = "stage"
    theme_id: str = "yearbook"
    status: SnapshotStatus = SnapshotStatus.EDITING
    modules: tuple[RecapModuleConfig, ...] = ()
    pinned_ids: tuple[str, ...] = ()
    ai_content: RecapAiContent = Field(default_factory=RecapAiContent)
    personal: RecapPersonalConfig = Field(default_factory=RecapPersonalConfig)
    show_contents: bool = True
    privacy_options: RecapPrivacyOptions = Field(default_factory=RecapPrivacyOptions)
    version_pins: RecapVersionPins
    source_imports_removed: bool = False
    plan_version: int = 1
    created_at_ms: int
    updated_at_ms: int
    frozen_at_ms: int | None = None


class PlanChanges(TypedDict, total=False):
    """Edits of a plan. A field that is missing or None stays as it is."""

    title: str | None
    subtitle: str | None
    epilogue: str | None
    theme_id: str | None
    modules: Sequence[RecapModuleConfig] | None
    personal: RecapPersonalConfig | None
    show_contents: bool | None
    pinned_ids: Sequence[str] | None
    privacy_options: RecapPrivacyOptions | None
    ai_content: RecapAiContent | None


class StoredSnapshotRecord(BaseModel):
    """Persisted AnalysisSnapshot metadata + decoded Class-A payload."""

    model_config = ConfigDict(frozen=True)

    snapshot_id: SnapshotId
    group_id: GroupId
    dataset_id: DatasetId | None = None
    status: SnapshotStatus
    version_pins: RecapVersionPins
    payload: dict[str, Any] = Field(default_factory=dict)
    source_imports_removed: bool = False
    created_at_ms: int
    updated_at_ms: int


class ThemePalette(BaseModel):
    """Theme color and zero-network system typography tokens."""

    model_config = ConfigDict(frozen=True)

    bg: str
    surface: str
    surface_alt: str
    ink: str
    muted: str
    border: str
    accent: str
    accent_secondary: str
    accent_soft: str
    badge_bg: str
    badge_text: str
    font_heading: str
    font_body: str
    is_dark: bool = False


class ThemeManifest(BaseModel):
    """Declarative manifest.json schema for Recap Studio themes."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    description: str
    version: str
    tone: str
    metric_slots: tuple[str, ...]
    ai_slots: tuple[str, ...]
    group_scenes: tuple[str, ...]
    personal_scenes: tuple[str, ...]
    tokens: ThemePalette
