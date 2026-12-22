"""Import probe, execution, and lossless deletion endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_import_service, get_source_browser
from app.api.schemas.dto import (
    DatasetDto,
    DeleteImportResponse,
    ExportTimeDto,
    GroupDto,
    ImportCountsDto,
    ImportCreateRequest,
    ImportCreateResponse,
    ImportProbeRequest,
    ImportProbeResponse,
    ImportRecordDto,
    JobDto,
    SourceBrowseEntryDto,
    SourceBrowseResponse,
    SourceShortcutDto,
)
from app.domain.ids import ImportId
from app.services.import_service import ImportService
from app.services.source_browser_service import SourceBrowserService

router = APIRouter(prefix="/api/imports", tags=["imports"])


@router.get("/browse", response_model=SourceBrowseResponse)
def browse_sources(
    browser: Annotated[SourceBrowserService, Depends(get_source_browser)],
    path: Annotated[str | None, Query(max_length=4096)] = None,
) -> SourceBrowseResponse:
    """Folder and `.json` names under one local folder, for picking an export."""
    res = browser.browse(path)
    return SourceBrowseResponse(
        path=res.path,
        parent=res.parent,
        is_export=res.is_export,
        entries=[SourceBrowseEntryDto.model_validate(e) for e in res.entries],
        truncated=res.truncated,
        shortcuts=[SourceShortcutDto(label=label, path=p) for label, p in res.shortcuts],
    )


@router.post("/probe", response_model=ImportProbeResponse)
def probe_import(
    body: ImportProbeRequest,
    service: Annotated[ImportService, Depends(get_import_service)],
) -> ImportProbeResponse:
    res = service.probe_source(
        body.source_path,
        user_confirmed_export_time_ms=body.user_confirmed_export_time_ms,
    )
    return ImportProbeResponse(
        source_type=res.source_type,
        source_label=res.source_label,
        peer_uid=res.peer_uid,
        group_name=res.group_name,
        manifest_hash=res.manifest_hash,
        export_time=ExportTimeDto(
            export_time_ms=res.export_time.export_time_ms,
            source=res.export_time.source,
            confidence=res.export_time.confidence,
        ),
        declared_total_messages=res.declared_total_messages,
        chunk_count=res.chunk_count,
    )


@router.post("", response_model=ImportCreateResponse)
def create_import(
    body: ImportCreateRequest,
    service: Annotated[ImportService, Depends(get_import_service)],
) -> ImportCreateResponse:
    res = service.import_source(
        body.source_path,
        user_confirmed_export_time_ms=body.user_confirmed_export_time_ms,
        override_declared=body.override_declared,
        allow_duplicate=body.allow_duplicate,
        dataset_name=body.dataset_name,
    )
    return ImportCreateResponse(
        group=GroupDto.model_validate(res.group.model_dump()),
        import_record=ImportRecordDto.model_validate(res.import_record.model_dump()),
        dataset=DatasetDto(
            dataset_id=str(res.dataset.dataset_id),
            group_id=str(res.dataset.group_id),
            name=res.dataset.name,
            import_ids=[str(i) for i in res.dataset.import_ids],
            start_ts_ms=res.dataset.start_ts_ms,
            end_ts_ms=res.dataset.end_ts_ms,
            created_at_ms=res.dataset.created_at_ms,
        ),
        job=JobDto.model_validate(res.job.model_dump()),
        counts=ImportCountsDto.model_validate(res.counts.model_dump()),
    )


@router.delete("/{import_id}", response_model=DeleteImportResponse)
def delete_import(
    import_id: str,
    service: Annotated[ImportService, Depends(get_import_service)],
    delete_frozen_plans: bool = False,
) -> DeleteImportResponse:
    deleted = service.delete_import(ImportId(import_id), delete_frozen_plans=delete_frozen_plans)
    return DeleteImportResponse(deleted=deleted, import_id=import_id)
