"""FastAPI dependency accessors reading from app.state.container."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from fastapi import Request

from app.jobs.runner import JobRunner
from app.services.ai_artifact_service import AiArtifactService
from app.services.ai_config_service import AiConfigService
from app.services.ai_ondemand_preview import OndemandPreviewBuilder
from app.services.ai_preview_service import AiPreviewService
from app.services.ai_run_service import AiRunService
from app.services.compare_service import CompareService
from app.services.conflict_audit_service import ConflictAuditService
from app.services.events_media_service import EventsMediaService
from app.services.group_admin_service import GroupAdminService
from app.services.history_service import HistoryService
from app.services.import_service import ImportService
from app.services.lexicon_memory_service import LexiconMemoryService
from app.services.network_service import NetworkEvolutionService
from app.services.source_browser_service import SourceBrowserService
from app.services.studio_ai_service import StudioAiService
from app.services.studio_service import StudioService
from app.services.vlm_service import VlmService
from app.services.workbench_service import WorkbenchService


class AiServiceProvider(Protocol):
    @property
    def ai_config_service(self) -> AiConfigService: ...

    @property
    def ai_preview_service(self) -> AiPreviewService: ...

    @property
    def ai_ondemand_preview(self) -> OndemandPreviewBuilder: ...

    @property
    def ai_run_service(self) -> AiRunService: ...

    @property
    def ai_artifact_service(self) -> AiArtifactService: ...

    @property
    def studio_ai_service(self) -> StudioAiService: ...

    @property
    def vlm_service(self) -> VlmService: ...


@dataclass(frozen=True)
class AiServices:
    """The services one AI route may need."""

    config: AiConfigService
    previews: AiPreviewService
    ondemand: OndemandPreviewBuilder
    runs: AiRunService
    artifacts: AiArtifactService
    studio: StudioAiService
    vlm: VlmService


def get_ai_services(request: Request) -> AiServices:
    provider: AiServiceProvider = request.app.state.container
    return AiServices(
        config=provider.ai_config_service,
        previews=provider.ai_preview_service,
        ondemand=provider.ai_ondemand_preview,
        runs=provider.ai_run_service,
        artifacts=provider.ai_artifact_service,
        studio=provider.studio_ai_service,
        vlm=provider.vlm_service,
    )


class ServiceProvider(Protocol):
    @property
    def import_service(self) -> ImportService: ...

    @property
    def source_browser(self) -> SourceBrowserService: ...

    @property
    def workbench_service(self) -> WorkbenchService: ...

    @property
    def lexicon_memory_service(self) -> LexiconMemoryService: ...

    @property
    def network_service(self) -> NetworkEvolutionService: ...

    @property
    def events_media_service(self) -> EventsMediaService: ...

    @property
    def studio_service(self) -> StudioService: ...

    @property
    def history_service(self) -> HistoryService: ...

    @property
    def conflict_audit_service(self) -> ConflictAuditService: ...

    @property
    def compare_service(self) -> CompareService: ...

    @property
    def group_admin_service(self) -> GroupAdminService: ...

    @property
    def job_runner(self) -> JobRunner: ...


def get_import_service(request: Request) -> ImportService:
    provider: ServiceProvider = request.app.state.container
    return provider.import_service


def get_source_browser(request: Request) -> SourceBrowserService:
    provider: ServiceProvider = request.app.state.container
    return provider.source_browser


def get_workbench_service(request: Request) -> WorkbenchService:
    provider: ServiceProvider = request.app.state.container
    return provider.workbench_service


def get_lexicon_memory_service(request: Request) -> LexiconMemoryService:
    provider: ServiceProvider = request.app.state.container
    return provider.lexicon_memory_service


def get_network_service(request: Request) -> NetworkEvolutionService:
    provider: ServiceProvider = request.app.state.container
    return provider.network_service


def get_events_media_service(request: Request) -> EventsMediaService:
    provider: ServiceProvider = request.app.state.container
    return provider.events_media_service


def get_studio_service(request: Request) -> StudioService:
    provider: ServiceProvider = request.app.state.container
    return provider.studio_service


def get_job_runner(request: Request) -> JobRunner:
    provider: ServiceProvider = request.app.state.container
    return provider.job_runner


def get_history_service(request: Request) -> HistoryService:
    provider: ServiceProvider = request.app.state.container
    return provider.history_service


def get_conflict_audit_service(request: Request) -> ConflictAuditService:
    provider: ServiceProvider = request.app.state.container
    return provider.conflict_audit_service


def get_compare_service(request: Request) -> CompareService:
    provider: ServiceProvider = request.app.state.container
    return provider.compare_service


def get_group_admin_service(request: Request) -> GroupAdminService:
    provider: ServiceProvider = request.app.state.container
    return provider.group_admin_service
