"""Startup crash recovery for dirty RUNNING jobs and incomplete imports/datasets."""

from __future__ import annotations

import time
from typing import Protocol

from app.domain.ids import ImportId
from app.domain.ports import JobRepository


class RunningImportJobInspector(JobRepository, Protocol):
    """JobRepository extension capable of listing interrupted RUNNING import targets."""

    def list_dirty_running_import_ids(self) -> list[str]: ...


class StagingImportCleaner(Protocol):
    """Minimal port for listing and rolling back incomplete imports and orphan datasets."""

    def list_staging_import_ids(self) -> list[ImportId]: ...

    def delete_import(self, import_id: ImportId) -> bool: ...

    def prune_orphan_datasets(self) -> int: ...


def recover_interrupted_jobs(repo: JobRepository) -> int:
    """Mark any stale RUNNING jobs from a prior crashed process as FAILED for retry."""
    return repo.recover_dirty_running_jobs(now_ms=int(time.time() * 1000))


def recover_incomplete_imports(
    job_repo: RunningImportJobInspector,
    cleaner: StagingImportCleaner,
) -> tuple[int, int]:
    """Atomically reconcile interrupted RUNNING import jobs, staging imports, and orphan datasets.

    Returns `(recovered_jobs_count, rolled_back_imports_count)`.
    """
    interrupted_imp_ids = [ImportId(i) for i in job_repo.list_dirty_running_import_ids()]
    recovered_jobs = job_repo.recover_dirty_running_jobs(now_ms=int(time.time() * 1000))
    staging_imp_ids = cleaner.list_staging_import_ids()

    to_rollback = list(dict.fromkeys([*staging_imp_ids, *interrupted_imp_ids]))
    rolled_back = 0
    for imp_id in to_rollback:
        if cleaner.delete_import(imp_id):
            rolled_back += 1

    cleaner.prune_orphan_datasets()
    return recovered_jobs, rolled_back
