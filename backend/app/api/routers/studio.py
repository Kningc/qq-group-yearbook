"""Recap Studio, Theme Registry, Freeze/Sync, and Offline Export thin HTTP router."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import HTMLResponse

from app.api.deps import get_studio_service
from app.api.schemas.studio_dto import (
    BlockCandidateDto,
    BlockChoicesDto,
    CardChoicesDto,
    PlanAiContentDto,
    PlanAiLineDto,
    PlanAiSectionDto,
    PlanChoicesResponse,
    PlanExportHtmlRequest,
    PlanExportPosterRequest,
    PlanExportZipRequest,
    PlanNetworkMemberDto,
    PlanNetworkResponse,
    RecapModuleDto,
    RecapPersonalConfigDto,
    RecapPlanCreateRequest,
    RecapPlanDto,
    RecapPlanUpdateRequest,
    RecapPrivacyOptionsDto,
    RecapVersionPinsDto,
    StudioMemberOptionDto,
    StudioPreviewResponse,
    StudioSceneBundleDto,
    ThemeManifestDto,
    ThemePaletteDto,
    ThemePosterPresetDto,
)
from app.domain.ids import DatasetId, GroupId, PlanId
from app.domain.recap_models import (
    PlanChanges,
    RecapAiContent,
    RecapModuleConfig,
    RecapPersonalConfig,
    RecapPlan,
    RecapPrivacyOptions,
    ThemeManifest,
)
from app.services.studio_service import StudioService
from app.services.studio_snapshot_builder import StudioPreviewResult

router = APIRouter(prefix="/api", tags=["studio"])


def _theme_dto(t: ThemeManifest) -> ThemeManifestDto:
    return ThemeManifestDto(
        id=t.id,
        name=t.name,
        description=t.description,
        version=t.version,
        tone=t.tone,
        metric_slots=list(t.metric_slots),
        ai_slots=list(t.ai_slots),
        group_scenes=list(t.group_scenes),
        personal_scenes=list(t.personal_scenes),
        poster_presets=[
            ThemePosterPresetDto(
                id=p.id,
                name=p.name,
                scope=p.scope,
                width=p.width,
                height=p.height,
                description=p.description,
            )
            for p in t.poster_presets
        ],
        tokens=ThemePaletteDto(**t.tokens.model_dump()),
    )


def plan_dto(p: RecapPlan) -> RecapPlanDto:
    return RecapPlanDto(
        plan_id=str(p.plan_id),
        group_id=str(p.group_id),
        dataset_id=str(p.dataset_id) if p.dataset_id is not None else None,
        snapshot_id=str(p.snapshot_id) if p.snapshot_id is not None else None,
        title=p.title,
        subtitle=p.subtitle,
        epilogue=p.epilogue,
        period_mode=p.period_mode,
        theme_id=p.theme_id,
        status=p.status,
        modules=[RecapModuleDto(**m.model_dump()) for m in p.modules],
        pinned_ids=list(p.pinned_ids),
        ai_content=PlanAiContentDto(
            sections=[
                PlanAiSectionDto(
                    section_id=s.section_id,
                    kind=s.kind,
                    title=s.title,
                    text=s.text,
                    subject_member_key=s.subject_member_key,
                    lines=[PlanAiLineDto(speaker=x.speaker, text=x.text) for x in s.lines],
                )
                for s in p.ai_content.sections
            ],
            show_page_words=p.ai_content.show_page_words,
            show_interpretation=p.ai_content.show_interpretation,
            show_awards=p.ai_content.show_awards,
            show_theatre=p.ai_content.show_theatre,
        ),
        personal=RecapPersonalConfigDto(**p.personal.model_dump()),
        show_contents=p.show_contents,
        privacy_options=RecapPrivacyOptionsDto(**p.privacy_options.model_dump()),
        version_pins=RecapVersionPinsDto(
            dataset_scope_hash=p.version_pins.dataset_scope_hash,
            import_ids=list(p.version_pins.import_ids),
            algorithm_version=p.version_pins.algorithm_version,
            lexicon_version=p.version_pins.lexicon_version,
            bot_roster_version=p.version_pins.bot_roster_version,
            timezone=p.version_pins.timezone,
            filter_preset=p.version_pins.filter_preset,
            ai_artifact_version=p.version_pins.ai_artifact_version,
            theme_plan_version=p.version_pins.theme_plan_version,
        ),
        source_imports_removed=p.source_imports_removed,
        plan_version=p.plan_version,
        created_at_ms=p.created_at_ms,
        updated_at_ms=p.updated_at_ms,
        frozen_at_ms=p.frozen_at_ms,
    )


def _plan_changes(body: RecapPlanUpdateRequest) -> PlanChanges:
    return PlanChanges(
        title=body.title,
        subtitle=body.subtitle,
        epilogue=body.epilogue,
        theme_id=body.theme_id,
        modules=(
            [RecapModuleConfig(**m.model_dump()) for m in body.modules]
            if body.modules is not None
            else None
        ),
        personal=(
            RecapPersonalConfig(**body.personal.model_dump()) if body.personal is not None else None
        ),
        show_contents=body.show_contents,
        pinned_ids=body.pinned_ids,
        privacy_options=(
            RecapPrivacyOptions(**body.privacy_options.model_dump())
            if body.privacy_options is not None
            else None
        ),
        ai_content=RecapAiContent(**body.ai_content.model_dump()) if body.ai_content else None,
    )


@router.get("/themes", response_model=list[ThemeManifestDto])
def list_themes(
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> list[ThemeManifestDto]:
    return [_theme_dto(t) for t in studio.list_themes()]


@router.get("/groups/{group_id}/plans", response_model=list[RecapPlanDto])
def list_group_plans(
    group_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> list[RecapPlanDto]:
    return [plan_dto(p) for p in studio.list_group_plans(GroupId(group_id))]


@router.get("/datasets/{dataset_id}/plans", response_model=list[RecapPlanDto])
def list_dataset_plans(
    dataset_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> list[RecapPlanDto]:
    return [plan_dto(p) for p in studio.list_dataset_plans(DatasetId(dataset_id))]


@router.post("/datasets/{dataset_id}/plans", response_model=RecapPlanDto)
def create_dataset_plan(
    dataset_id: str,
    body: RecapPlanCreateRequest,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> RecapPlanDto:
    priv = (
        RecapPrivacyOptions(**body.privacy_options.model_dump())
        if body.privacy_options is not None
        else None
    )
    created = studio.create_plan(
        DatasetId(dataset_id),
        title=body.title,
        subtitle=body.subtitle,
        epilogue=body.epilogue,
        theme_id=body.theme_id,
        timezone=body.timezone,
        pinned_ids=body.pinned_ids,
        privacy_options=priv,
    )
    return plan_dto(created)


@router.get("/datasets/{dataset_id}/plans/{plan_id}", response_model=RecapPlanDto)
def get_dataset_plan(
    dataset_id: str,
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> RecapPlanDto:
    return plan_dto(studio.get_plan(PlanId(plan_id), dataset_id=DatasetId(dataset_id)))


@router.put("/datasets/{dataset_id}/plans/{plan_id}", response_model=RecapPlanDto)
def update_dataset_plan(
    dataset_id: str,
    plan_id: str,
    body: RecapPlanUpdateRequest,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> RecapPlanDto:
    updated = studio.update_plan(
        PlanId(plan_id), dataset_id=DatasetId(dataset_id), **_plan_changes(body)
    )
    return plan_dto(updated)


@router.delete("/datasets/{dataset_id}/plans/{plan_id}")
def delete_dataset_plan(
    dataset_id: str,
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> dict[str, bool]:
    return {"deleted": studio.delete_plan(PlanId(plan_id), dataset_id=DatasetId(dataset_id))}


@router.post("/datasets/{dataset_id}/plans/{plan_id}/sync", response_model=RecapPlanDto)
def sync_dataset_plan(
    dataset_id: str,
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> RecapPlanDto:
    return plan_dto(studio.sync_plan(DatasetId(dataset_id), PlanId(plan_id)))


@router.post("/datasets/{dataset_id}/plans/{plan_id}/freeze", response_model=RecapPlanDto)
def freeze_dataset_plan(
    dataset_id: str,
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> RecapPlanDto:
    return plan_dto(studio.freeze_plan(DatasetId(dataset_id), PlanId(plan_id)))


@router.get("/plans/{plan_id}", response_model=RecapPlanDto)
def get_plan_by_id(
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> RecapPlanDto:
    return plan_dto(studio.get_plan(PlanId(plan_id)))


@router.delete("/plans/{plan_id}")
def delete_plan_by_id(
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> dict[str, bool]:
    return {"deleted": studio.delete_plan(PlanId(plan_id))}


@router.get("/plans/{plan_id}/network", response_model=PlanNetworkResponse)
def get_plan_network(
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
    layer: Annotated[str, Query()] = "merged",
) -> PlanNetworkResponse:
    data = studio.get_plan_network(PlanId(plan_id), layer=layer)
    return PlanNetworkResponse(
        plan_id=str(data["plan_id"]),
        status=str(data["status"]),
        scope=str(data["scope"]),
        layer=str(data["layer"]),
        nodes=list(data["nodes"]),
        view_edges=list(data["view_edges"]),
        members={mk: PlanNetworkMemberDto(**m) for mk, m in (data.get("members") or {}).items()},
    )


@router.get("/plans/{plan_id}/preview", response_model=StudioPreviewResponse)
def get_plan_preview(
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
    theme_id: Annotated[str | None, Query()] = None,
) -> StudioPreviewResponse:
    return _preview_response(studio.build_plan_preview(PlanId(plan_id), theme_id=theme_id))


@router.post("/plans/{plan_id}/preview", response_model=StudioPreviewResponse)
def preview_plan_changes(
    plan_id: str,
    body: RecapPlanUpdateRequest,
    studio: Annotated[StudioService, Depends(get_studio_service)],
) -> StudioPreviewResponse:
    """Preview edits before they are saved; nothing is stored."""
    return _preview_response(studio.preview_plan_changes(PlanId(plan_id), **_plan_changes(body)))


@router.get("/plans/{plan_id}/choices", response_model=PlanChoicesResponse)
def get_plan_choices(
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
    member_key: Annotated[str | None, Query()] = None,
) -> PlanChoicesResponse:
    """Parts of every chapter with their candidates, for the group or for one member's page."""
    found = studio.get_plan_choices(PlanId(plan_id), member_key=member_key)
    return PlanChoicesResponse(
        outdated=found.outdated,
        cards=[
            CardChoicesDto(
                card_id=card.card_id,
                title=card.title,
                blocks=[
                    BlockChoicesDto(
                        id=block.spec.id,
                        label=block.spec.label,
                        kind=block.spec.kind,
                        shown=block.spec.shown,
                        candidates=[
                            BlockCandidateDto(
                                key=c.key,
                                label=c.label,
                                count=c.count,
                                extra=c.extra,
                                about=str(c.row.get("text") or "") if c.row.get("ai") else "",
                                md5=c.md5,
                            )
                            for c in block.candidates
                        ],
                    )
                    for block in card.blocks
                ],
            )
            for card in found.cards
        ],
    )


def _preview_response(res: StudioPreviewResult) -> StudioPreviewResponse:
    b = res.bundle
    return StudioPreviewResponse(
        plan=plan_dto(res.plan),
        bundle=StudioSceneBundleDto(
            schemaVersion=b.schema_version,
            planId=b.plan_id,
            themeId=b.theme_id,
            groupTitle=b.group_title,
            subtitle=b.subtitle,
            epilogue=b.epilogue,
            periodLabel=b.period_label,
            periodMode=b.period_mode,
            periodBadge=b.period_badge,
            status=b.status,
            frozen=b.frozen,
            sourceImportsRemoved=b.source_imports_removed,
            versionPins=b.version_pins,
            privacyOptions=b.privacy_options,
            cards=b.cards,
            personalBundles=b.personal_bundles,
            pinnedHighlights=b.pinned_highlights,
            embeddedAssets=b.embedded_assets,
            embeddedAssetBytes=b.embedded_asset_bytes,
            privacyWarnings=b.privacy_warnings,
            manualCopyWarnings=b.manual_copy_warnings,
            aiReviewFlags=b.ai_review_flags,
            aiSections=b.ai_sections,
            posterSummary=b.poster_summary,
            showContents=b.show_contents,
            showPersonalContents=b.show_personal_contents,
        ),
        member_options=[
            StudioMemberOptionDto(
                member_key=o.member_key,
                person_id=o.person_id,
                display_name=o.display_name,
                valid_message_count=o.valid_message_count,
                behavior_code=o.behavior_code,
            )
            for o in res.member_options
        ],
    )


@router.post("/plans/{plan_id}/export/html", response_class=HTMLResponse)
def export_plan_html(
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
    body: PlanExportHtmlRequest | None = None,
) -> HTMLResponse:
    filename, html_doc = studio.export_plan_html(
        PlanId(plan_id), theme_id=body.theme_id if body else None
    )
    return HTMLResponse(
        content=html_doc,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/plans/{plan_id}/export/zip")
def export_plan_zip(
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
    body: PlanExportZipRequest | None = None,
) -> Response:
    filename, zip_bytes = studio.export_plan_zip(
        PlanId(plan_id), theme_id=body.theme_id if body else None
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/plans/{plan_id}/export/poster")
def export_plan_poster(
    plan_id: str,
    studio: Annotated[StudioService, Depends(get_studio_service)],
    body: PlanExportPosterRequest | None = None,
) -> Response:
    req = body or PlanExportPosterRequest()
    filename, png_bytes = studio.export_plan_poster(
        PlanId(plan_id),
        scope=req.scope,
        member_key=req.member_key,
        person_id=req.person_id,
        preset_id=req.preset_id,
        theme_id=req.theme_id,
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
