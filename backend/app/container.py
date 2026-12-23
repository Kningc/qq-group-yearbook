"""Explicit dependency injection container (zero implicit global singletons)."""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.ai.gateway import OpenAiGateway
from app.ai.preview_binder import HashPreviewBinder
from app.config import AppConfig
from app.ingestion.adapter import QceSourceAdapter
from app.jobs.recovery import recover_incomplete_imports
from app.jobs.runner import JobRunner
from app.measure import domains as _measure_domains  # noqa: F401
from app.measure.dag import MeasureEngine
from app.measure.registry import DEFAULT_REGISTRY
from app.services.ai_config_service import AiConfigService
from app.services.ai_grant_service import AiGrantService
from app.services.ai_material import AiMaterialLoader
from app.services.ai_note_service import AiNoteService
from app.services.ai_report_material import ReportMaterial
from app.services.ai_requests import AiRequestBuilder
from app.services.ai_run_service import AiRunService
from app.services.compare_service import CompareService
from app.services.conflict_audit_service import ConflictAuditService
from app.services.events_media_service import EventsMediaService
from app.services.group_admin_service import GroupAdminService
from app.services.history_service import HistoryService
from app.services.import_service import ImportService
from app.services.lexicon_memory_service import LexiconMemoryService
from app.services.network_service import NetworkEvolutionService
from app.services.quote_provenance import QuoteProvenanceAuditor
from app.services.source_browser_service import SourceBrowserService
from app.services.studio_service import StudioService
from app.services.vlm_service import VlmService
from app.services.workbench_service import WorkbenchService
from app.storage.cache import SqliteMetricCache
from app.storage.db import SqliteDatabase
from app.storage.migrations.runner import run_migrations
from app.storage.repos.ai_captions import SqliteVlmCaptionRepository
from app.storage.repos.ai_config import SqliteAiConfigRepository
from app.storage.repos.ai_notes import SqliteAiGrantRepository, SqliteAiNoteRepository
from app.storage.repos.ai_runs import SqliteAiRunRepository
from app.storage.repos.assets import SqliteAssetRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.event_overrides import SqliteEventOverrideRepository
from app.storage.repos.export_time import SqliteExportTimeRepository
from app.storage.repos.group_purge import SqliteGroupPurger
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.history import SqliteHistoryRepository
from app.storage.repos.jobs import SqliteJobRepository
from app.storage.repos.lexicon import SqliteLexiconRepository
from app.storage.repos.members import SqliteMemberRepository
from app.storage.repos.messages import SqliteMessageRepository
from app.storage.repos.pins import SqlitePinRepository
from app.storage.repos.recap import SqliteRecapRepository
from app.storage.search import SqliteSearchEngine
from app.storage.secret_store import LocalSecretStore
from app.storage.thumbnail_cache import BoundedThumbnailCache


@dataclass(frozen=True)
class AppContainer:
    """Explicitly wired application dependencies."""

    config: AppConfig
    db: SqliteDatabase
    adapter: QceSourceAdapter
    group_repo: SqliteGroupRepository
    message_repo: SqliteMessageRepository
    member_repo: SqliteMemberRepository
    dataset_repo: SqliteDatasetRepository
    asset_repo: SqliteAssetRepository
    job_repo: SqliteJobRepository
    lexicon_repo: SqliteLexiconRepository
    pin_repo: SqlitePinRepository
    recap_repo: SqliteRecapRepository
    override_repo: SqliteEventOverrideRepository
    thumbnail_cache: BoundedThumbnailCache
    job_runner: JobRunner
    metric_cache: SqliteMetricCache
    search_engine: SqliteSearchEngine
    measure_engine: MeasureEngine
    import_service: ImportService
    source_browser: SourceBrowserService
    workbench_service: WorkbenchService
    lexicon_memory_service: LexiconMemoryService
    network_service: NetworkEvolutionService
    events_media_service: EventsMediaService
    studio_service: StudioService
    history_service: HistoryService
    conflict_audit_service: ConflictAuditService
    compare_service: CompareService
    group_admin_service: GroupAdminService
    ai_binder: HashPreviewBinder
    ai_gateway: OpenAiGateway
    ai_config_service: AiConfigService
    ai_grant_service: AiGrantService
    ai_note_service: AiNoteService
    ai_run_service: AiRunService
    vlm_service: VlmService


def build_container(
    config: AppConfig, *, ai_transport: httpx.AsyncBaseTransport | None = None
) -> AppContainer:
    """Construct, migrate, and recover all application dependencies.

    `ai_transport` replaces the network below the AI gateway; tests use it to stay offline.
    """
    db = SqliteDatabase(config.db_path)
    run_migrations(db)

    adapter = QceSourceAdapter(allowed_roots=config.allowed_import_roots)
    group_repo = SqliteGroupRepository(db)
    message_repo = SqliteMessageRepository(db)
    member_repo = SqliteMemberRepository(db)
    dataset_repo = SqliteDatasetRepository(db, member_repo)
    asset_repo = SqliteAssetRepository(db)
    job_repo = SqliteJobRepository(db)
    lexicon_repo = SqliteLexiconRepository(db)
    pin_repo = SqlitePinRepository(db)
    recap_repo = SqliteRecapRepository(db)
    override_repo = SqliteEventOverrideRepository(db)
    thumbnail_cache = BoundedThumbnailCache(
        config.data_dir / "thumbnails",
        max_bytes=config.thumbnail_cache_max_bytes,
    )
    history_repo = SqliteHistoryRepository(db)
    metric_cache = SqliteMetricCache(db)
    search_engine = SqliteSearchEngine(db)
    measure_engine = MeasureEngine(DEFAULT_REGISTRY, cache=metric_cache)

    recover_incomplete_imports(job_repo, group_repo)
    job_runner = JobRunner(job_repo)
    quote_auditor = QuoteProvenanceAuditor(
        group_repo=group_repo,
        recap_repo=recap_repo,
        message_repo=message_repo,
        member_repo=member_repo,
        pin_repo=pin_repo,
    )
    import_service = ImportService(
        adapter=adapter,
        group_repo=group_repo,
        message_repo=message_repo,
        member_repo=member_repo,
        dataset_repo=dataset_repo,
        asset_repo=asset_repo,
        job_runner=job_runner,
        quote_auditor=quote_auditor,
        metric_cache=metric_cache,
        lexicon_repo=lexicon_repo,
    )
    workbench_service = WorkbenchService(
        group_repo=group_repo,
        member_repo=member_repo,
        dataset_repo=dataset_repo,
        asset_repo=asset_repo,
        search_engine=search_engine,
        measure_engine=measure_engine,
        metric_cache=metric_cache,
        history_repo=history_repo,
        lexicon_repo=lexicon_repo,
    )
    lexicon_memory_service = LexiconMemoryService(
        group_repo=group_repo,
        dataset_repo=dataset_repo,
        lexicon_repo=lexicon_repo,
        pin_repo=pin_repo,
        search_engine=search_engine,
        metric_cache=metric_cache,
    )
    network_service = NetworkEvolutionService(
        group_repo=group_repo,
        dataset_repo=dataset_repo,
        lexicon_repo=lexicon_repo,
        measure_engine=measure_engine,
    )
    events_media_service = EventsMediaService(
        group_repo=group_repo,
        dataset_repo=dataset_repo,
        lexicon_repo=lexicon_repo,
        pin_repo=pin_repo,
        override_repo=override_repo,
        asset_repo=asset_repo,
        thumbnail_cache=thumbnail_cache,
    )
    history_service = HistoryService(
        group_repo=group_repo,
        dataset_repo=dataset_repo,
        history_repo=history_repo,
        export_time_repo=SqliteExportTimeRepository(db),
        metric_cache=metric_cache,
        quote_auditor=quote_auditor,
    )
    conflict_audit_service = ConflictAuditService(
        group_repo=group_repo,
        dataset_repo=dataset_repo,
        asset_repo=asset_repo,
        history_repo=history_repo,
    )
    compare_service = CompareService(
        group_repo=group_repo,
        dataset_repo=dataset_repo,
        lexicon_repo=lexicon_repo,
        history_repo=history_repo,
    )

    ai_run_repo = SqliteAiRunRepository(db)
    ai_run_repo.recover_running()
    caption_repo = SqliteVlmCaptionRepository(db)
    ai_config_service = AiConfigService(
        config_repo=SqliteAiConfigRepository(db),
        secrets=LocalSecretStore(config.data_dir / "secrets" / "ai_keys.json"),
        enabled_by_default=config.ai_enabled,
    )
    ai_binder = HashPreviewBinder()
    ai_gateway = OpenAiGateway(
        binder=ai_binder,
        is_enabled=ai_config_service.is_enabled,
        key_lookup=ai_config_service.lookup_key,
        transport=ai_transport,
    )
    material = AiMaterialLoader(
        group_repo=group_repo,
        dataset_repo=dataset_repo,
        vlm_repo=caption_repo,
        workbench=workbench_service,
    )
    ai_note_service = AiNoteService(
        repo=SqliteAiNoteRepository(db),
        captions=caption_repo,
        material=material,
        members=member_repo,
    )
    studio_service = StudioService(
        group_repo=group_repo,
        member_repo=member_repo,
        dataset_repo=dataset_repo,
        asset_repo=asset_repo,
        pin_repo=pin_repo,
        recap_repo=recap_repo,
        workbench_service=workbench_service,
        network_service=network_service,
        events_media_service=events_media_service,
        ai_notes=ai_note_service.for_report,
    )
    vlm_service = VlmService(
        config=ai_config_service,
        material=material,
        caption_repo=caption_repo,
        asset_repo=asset_repo,
        group_repo=group_repo,
    )
    ai_grant_service = AiGrantService(repo=SqliteAiGrantRepository(db), config=ai_config_service)
    ai_run_service = AiRunService(
        config=ai_config_service,
        grants=ai_grant_service,
        binder=ai_binder,
        gateway=ai_gateway,
        builder=AiRequestBuilder(
            config=ai_config_service,
            material=material,
            network=network_service,
            compare=compare_service,
            notes=ai_note_service,
            report=ReportMaterial(studio=studio_service, notes=ai_note_service),
        ),
        run_repo=ai_run_repo,
        job_runner=job_runner,
        material=material,
        notes=ai_note_service,
        vlm=vlm_service,
    )

    return AppContainer(
        config=config,
        db=db,
        adapter=adapter,
        group_repo=group_repo,
        message_repo=message_repo,
        member_repo=member_repo,
        dataset_repo=dataset_repo,
        asset_repo=asset_repo,
        job_repo=job_repo,
        lexicon_repo=lexicon_repo,
        pin_repo=pin_repo,
        recap_repo=recap_repo,
        override_repo=override_repo,
        thumbnail_cache=thumbnail_cache,
        job_runner=job_runner,
        metric_cache=metric_cache,
        search_engine=search_engine,
        measure_engine=measure_engine,
        import_service=import_service,
        source_browser=SourceBrowserService(allowed_roots=config.allowed_import_roots),
        workbench_service=workbench_service,
        lexicon_memory_service=lexicon_memory_service,
        network_service=network_service,
        events_media_service=events_media_service,
        studio_service=studio_service,
        history_service=history_service,
        conflict_audit_service=conflict_audit_service,
        compare_service=compare_service,
        group_admin_service=GroupAdminService(
            group_repo=group_repo,
            purger=SqliteGroupPurger(db),
            thumbnail_cache=thumbnail_cache,
        ),
        ai_binder=ai_binder,
        ai_gateway=ai_gateway,
        ai_config_service=ai_config_service,
        ai_grant_service=ai_grant_service,
        ai_note_service=ai_note_service,
        ai_run_service=ai_run_service,
        vlm_service=vlm_service,
    )
