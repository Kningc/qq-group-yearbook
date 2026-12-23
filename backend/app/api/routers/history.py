"""HTTP routes: merged datasets, conflict audit, export-time confirmation, observations."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_conflict_audit_service, get_history_service
from app.api.routers.lexicon_memory import _member_dto
from app.api.schemas.dto import DatasetDto, ImportCountsDto, ImportRecordDto
from app.api.schemas.history_dto import (
    ConflictAuditResponse,
    ConflictCategory,
    DatasetHistoryResponse,
    DatasetPatchRequest,
    DeleteImpactResponse,
    ExportTimePatchRequest,
    ExportTimePatchResponse,
    IdentityDifferenceDto,
    ImportContributionDto,
    ImportOverlapDto,
    MediaPathAuditDto,
    MergePreviewRequest,
    MessageConflictDto,
    ObservationHistoryResponse,
    ObservationTrackDto,
)
from app.domain.entities import Dataset, ImportRecord
from app.domain.ids import DatasetId, GroupId, ImportId
from app.services.conflict_audit_service import ConflictAuditService
from app.services.history_models import DatasetHistory
from app.services.history_service import HistoryService

router = APIRouter(tags=["history"])

HistoryDep = Annotated[HistoryService, Depends(get_history_service)]


def _import_dto(imp: ImportRecord) -> ImportRecordDto:
    return ImportRecordDto.model_validate(imp.model_dump())


def _dataset_dto(ds: Dataset) -> DatasetDto:
    return DatasetDto.model_validate(ds.model_dump())


def _history_response(h: DatasetHistory, *, persisted: bool) -> DatasetHistoryResponse:
    return DatasetHistoryResponse(
        algorithm_version=h.algorithm_version,
        dataset=_dataset_dto(h.dataset) if persisted else None,
        counts=ImportCountsDto.model_validate(h.counts.model_dump()),
        unique_message_count=h.breakdown.unique_message_count,
        overlapped_message_count=h.breakdown.overlapped_message_count,
        overlap_rate=h.breakdown.overlap_rate,
        conflict_message_count=h.conflict_message_count,
        window_excluded_record_count=h.breakdown.window_excluded_record_count,
        first_ts_ms=h.breakdown.first_ts_ms,
        last_ts_ms=h.breakdown.last_ts_ms,
        imports=[_import_dto(i) for i in h.imports],
        contributions=[ImportContributionDto.model_validate(c) for c in h.breakdown.contributions],
        overlaps=[ImportOverlapDto.model_validate(o) for o in h.breakdown.overlaps],
    )


@router.post("/api/groups/{group_id}/merge-preview", response_model=DatasetHistoryResponse)
def preview_merge(
    group_id: str, body: MergePreviewRequest, service: HistoryDep
) -> DatasetHistoryResponse:
    """Six-layer funnel and overlap for a selection of same-group imports (nothing is saved)."""
    res = service.preview_merge(
        GroupId(group_id),
        [ImportId(i) for i in body.import_ids],
        start_ts_ms=body.start_ts_ms,
        end_ts_ms=body.end_ts_ms,
    )
    return _history_response(res, persisted=False)


@router.get("/api/datasets/{dataset_id}/history", response_model=DatasetHistoryResponse)
def get_dataset_history(dataset_id: str, service: HistoryDep) -> DatasetHistoryResponse:
    return _history_response(service.get_history(DatasetId(dataset_id)), persisted=True)


@router.patch("/api/datasets/{dataset_id}", response_model=DatasetDto)
def patch_dataset(dataset_id: str, body: DatasetPatchRequest, service: HistoryDep) -> DatasetDto:
    updated = service.update_dataset(
        DatasetId(dataset_id),
        name=body.name,
        import_ids=[ImportId(i) for i in body.import_ids] if body.import_ids is not None else None,
        start_ts_ms=body.start_ts_ms,
        end_ts_ms=body.end_ts_ms,
        clear_window=body.clear_window,
    )
    return _dataset_dto(updated)


@router.get("/api/datasets/{dataset_id}/history/conflicts", response_model=ConflictAuditResponse)
def get_conflict_audit(
    dataset_id: str,
    service: Annotated[ConflictAuditService, Depends(get_conflict_audit_service)],
    category: Annotated[ConflictCategory, Query()] = "message_fact",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConflictAuditResponse:
    res = service.audit_conflicts(
        DatasetId(dataset_id), category=category, limit=limit, offset=offset
    )
    return ConflictAuditResponse(
        algorithm_version=res.algorithm_version,
        dataset_id=res.dataset_id,
        category=category,
        totals=res.totals,
        total=res.total,
        imports=[_import_dto(i) for i in res.imports],
        messages=[MessageConflictDto.model_validate(m) for m in res.messages],
        identities=[IdentityDifferenceDto.model_validate(i) for i in res.identities],
        media_paths=[MediaPathAuditDto.model_validate(p) for p in res.media_paths],
        members={k: _member_dto(v) for k, v in res.members.items()},
    )


@router.get(
    "/api/datasets/{dataset_id}/history/observations", response_model=ObservationHistoryResponse
)
def get_observation_history(
    dataset_id: str,
    service: HistoryDep,
    only_differences: Annotated[bool, Query()] = False,
) -> ObservationHistoryResponse:
    res = service.get_observation_history(DatasetId(dataset_id), only_differences=only_differences)
    return ObservationHistoryResponse(
        algorithm_version=res.algorithm_version,
        dataset_id=res.dataset_id,
        mode=res.mode,
        downgrade_reason=res.downgrade_reason,
        disclaimer=res.disclaimer,
        imports=[_import_dto(i) for i in res.imports],
        tracks=[ObservationTrackDto.model_validate(t) for t in res.tracks],
        members={k: _member_dto(v) for k, v in res.members.items()},
    )


@router.patch("/api/imports/{import_id}/export-time", response_model=ExportTimePatchResponse)
def patch_export_time(
    import_id: str, body: ExportTimePatchRequest, service: HistoryDep
) -> ExportTimePatchResponse:
    change = service.confirm_export_time(
        ImportId(import_id),
        export_time_ms=body.export_time_ms,
        override_declared=body.override_declared,
        revert=body.revert,
    )
    return ExportTimePatchResponse(
        import_record=_import_dto(change.record),
        recalculated_message_count=change.recalculated_message_count,
        changed_active_variant_count=change.changed_active_variant_count,
        refreshed_observation_count=change.refreshed_observation_count,
        removed_pin_count=change.removed_pin_count,
    )


@router.get("/api/imports/{import_id}/delete-impact", response_model=DeleteImpactResponse)
def get_delete_impact(import_id: str, service: HistoryDep) -> DeleteImpactResponse:
    """Dry-run: what deleting this import removes, rolls back, and which reports it touches."""
    return DeleteImpactResponse.model_validate(service.get_delete_impact(ImportId(import_id)))
