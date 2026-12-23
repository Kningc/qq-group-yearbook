"""Pydantic request/response DTOs for Recap Studio & Themes REST API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.ai_models import SectionKind
from app.domain.enums import AvailabilityStatus, InteractionScope, SnapshotStatus


class ThemePosterPresetDto(BaseModel):
    id: str
    name: str
    scope: str
    width: int
    height: int
    description: str


class ThemePaletteDto(BaseModel):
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
    is_dark: bool


class ThemeManifestDto(BaseModel):
    id: str
    name: str
    description: str
    version: str
    tone: str
    metric_slots: list[str]
    ai_slots: list[str]
    group_scenes: list[str]
    personal_scenes: list[str]
    poster_presets: list[ThemePosterPresetDto]
    tokens: ThemePaletteDto


class RecapVersionPinsDto(BaseModel):
    dataset_scope_hash: str
    import_ids: list[str]
    algorithm_version: str
    lexicon_version: int
    bot_roster_version: int
    timezone: str
    filter_preset: dict[str, Any] = Field(default_factory=dict)
    ai_artifact_version: str
    theme_plan_version: str


class RecapBlockConfigDto(BaseModel):
    enabled: bool = True
    picks: list[str] | None = Field(default=None, max_length=100)
    limit: int | None = Field(default=None, ge=1, le=50)


class RecapPersonalCardDto(BaseModel):
    enabled: bool = True
    blocks: dict[str, RecapBlockConfigDto] = Field(default_factory=dict)


class RecapPersonalConfigDto(BaseModel):
    cards: dict[str, RecapPersonalCardDto] = Field(default_factory=dict)
    picks: dict[str, dict[str, list[str]]] = Field(default_factory=dict)
    show_contents: bool = True


class RecapModuleDto(BaseModel):
    id: str
    enabled: bool = True
    title: str
    subtitle: str = ""
    note: str = ""
    ai_copy: str = ""
    availability: AvailabilityStatus = AvailabilityStatus.OK
    auto_omitted: bool = False
    omit_reason: str | None = None
    blocks: dict[str, RecapBlockConfigDto] = Field(default_factory=dict)


class RecapPrivacyOptionsDto(BaseModel):
    anonymous_mode: bool = False
    enable_personal_views: bool = True
    embed_stickers: bool = True
    sticker_max_px: int = Field(default=192, ge=48, le=512)
    embed_max_total_bytes: int = Field(default=1_500_000, ge=0, le=10_000_000)
    allow_selected_quotes: bool = True
    interaction_scope: InteractionScope = InteractionScope.ALL


class PlanAiLineDto(BaseModel):
    speaker: str = Field(max_length=60)
    text: str = Field(max_length=600)


class PlanAiSectionDto(BaseModel):
    """An award, the fictional scene, or a piece attached by an older version."""

    section_id: str = Field(min_length=1, max_length=60)
    kind: SectionKind
    title: str = Field(default="", max_length=200)
    text: str = Field(default="", max_length=4_000)
    subject_member_key: str | None = None
    lines: list[PlanAiLineDto] = Field(default_factory=list, max_length=60)


class PlanAiContentDto(BaseModel):
    sections: list[PlanAiSectionDto] = Field(default_factory=list, max_length=200)
    show_page_words: bool = True
    show_interpretation: bool = True
    show_awards: bool = True
    show_theatre: bool = True


class RecapPlanDto(BaseModel):
    plan_id: str
    group_id: str
    dataset_id: str | None = None
    snapshot_id: str | None = None
    title: str
    subtitle: str
    epilogue: str
    period_mode: str
    theme_id: str
    status: SnapshotStatus
    modules: list[RecapModuleDto]
    pinned_ids: list[str]
    ai_content: PlanAiContentDto = Field(default_factory=PlanAiContentDto)
    personal: RecapPersonalConfigDto = Field(default_factory=RecapPersonalConfigDto)
    show_contents: bool = True
    privacy_options: RecapPrivacyOptionsDto
    version_pins: RecapVersionPinsDto
    source_imports_removed: bool
    plan_version: int
    created_at_ms: int
    updated_at_ms: int
    frozen_at_ms: int | None = None


class RecapPlanCreateRequest(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    epilogue: str | None = None
    theme_id: str = "yearbook"
    timezone: str | None = None
    pinned_ids: list[str] | None = None
    privacy_options: RecapPrivacyOptionsDto | None = None


class RecapPlanUpdateRequest(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    epilogue: str | None = None
    theme_id: str | None = None
    modules: list[RecapModuleDto] | None = None
    personal: RecapPersonalConfigDto | None = None
    show_contents: bool | None = None
    pinned_ids: list[str] | None = None
    privacy_options: RecapPrivacyOptionsDto | None = None
    ai_content: PlanAiContentDto | None = None


class StudioMemberOptionDto(BaseModel):
    member_key: str
    person_id: str
    display_name: str
    valid_message_count: int
    behavior_code: str | None = None


class StudioSceneBundleDto(BaseModel):
    schemaVersion: str  # noqa: N815
    planId: str | None = None  # noqa: N815
    themeId: str  # noqa: N815
    groupTitle: str  # noqa: N815
    subtitle: str = ""
    epilogue: str = ""
    periodLabel: str  # noqa: N815
    periodMode: str  # noqa: N815
    periodBadge: str  # noqa: N815
    status: str
    frozen: bool
    sourceImportsRemoved: bool  # noqa: N815
    versionPins: dict[str, Any] = Field(default_factory=dict)  # noqa: N815
    privacyOptions: dict[str, Any] = Field(default_factory=dict)  # noqa: N815
    cards: list[dict[str, Any]] = Field(default_factory=list)
    personalBundles: list[dict[str, Any]] = Field(default_factory=list)  # noqa: N815
    pinnedHighlights: list[dict[str, Any]] = Field(default_factory=list)  # noqa: N815
    embeddedAssets: dict[str, str] = Field(default_factory=dict)  # noqa: N815
    embeddedAssetBytes: int = 0  # noqa: N815
    privacyWarnings: list[str] = Field(default_factory=list)  # noqa: N815
    manualCopyWarnings: list[str] = Field(default_factory=list)  # noqa: N815
    aiReviewFlags: list[str] = Field(default_factory=list)  # noqa: N815
    aiSections: list[dict[str, Any]] = Field(default_factory=list)  # noqa: N815
    posterSummary: dict[str, Any] = Field(default_factory=dict)  # noqa: N815
    showContents: bool = True  # noqa: N815
    showPersonalContents: bool = True  # noqa: N815


class StudioPreviewResponse(BaseModel):
    plan: RecapPlanDto
    bundle: StudioSceneBundleDto
    member_options: list[StudioMemberOptionDto] = Field(default_factory=list)


class BlockCandidateDto(BaseModel):
    key: str
    label: str
    count: int
    extra: str = ""
    #: What the AI wrote about it, for candidates that are whole stories.
    about: str = ""
    md5: str | None = None


class BlockChoicesDto(BaseModel):
    id: str
    label: str
    kind: Literal["switch", "pick", "top"]
    shown: int
    candidates: list[BlockCandidateDto] = Field(default_factory=list)


class CardChoicesDto(BaseModel):
    card_id: str
    title: str
    blocks: list[BlockChoicesDto]


class PlanChoicesResponse(BaseModel):
    cards: list[CardChoicesDto]
    #: Newer statistics would offer more candidates.
    outdated: bool = False


class PlanExportHtmlRequest(BaseModel):
    theme_id: str | None = None


class PlanExportZipRequest(BaseModel):
    theme_id: str | None = None


class PlanExportPosterRequest(BaseModel):
    scope: str = Field(default="group", pattern="^(group|personal)$")
    member_key: str | None = None
    person_id: str | None = None
    preset_id: str | None = None
    theme_id: str | None = None


class PlanNetworkMemberDto(BaseModel):
    member_key: str
    display_name: str
    hide_in_share: bool
    is_bot_confirmed: bool


class PlanNetworkResponse(BaseModel):
    plan_id: str
    status: str
    scope: str
    layer: str
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    view_edges: list[dict[str, Any]] = Field(default_factory=list)
    members: dict[str, PlanNetworkMemberDto] = Field(default_factory=dict)
