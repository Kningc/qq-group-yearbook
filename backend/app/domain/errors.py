"""Unified domain exception hierarchy."""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Base error for all domain-level invariant violations."""

    code: str = "DOMAIN_ERROR"
    http_status: int = 400

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, Any] = details or {}


class UnsupportedChatTypeError(DomainError):
    """Raised when an input source is not a confirmed QQ group chat."""

    code = "UNSUPPORTED_CHAT_TYPE"
    http_status = 422


class PathTraversalError(DomainError):
    """Raised when a manifest or resource path escapes the authorized root."""

    code = "PATH_TRAVERSAL"
    http_status = 400


class InvalidSourceError(DomainError):
    """Raised when an input file or directory is not a valid QCE export."""

    code = "INVALID_SOURCE"
    http_status = 422


class GroupMismatchError(DomainError):
    """Raised when attempting to merge imports from different groups."""

    code = "GROUP_MISMATCH"
    http_status = 409


class DuplicateImportError(DomainError):
    """Raised when the exact same manifest has already been committed."""

    code = "DUPLICATE_IMPORT"
    http_status = 409


class NotFoundError(DomainError):
    """Raised when a requested domain entity does not exist."""

    code = "NOT_FOUND"
    http_status = 404


class JobStateError(DomainError):
    """Raised on an invalid job state machine transition."""

    code = "INVALID_JOB_STATE"
    http_status = 409


class UnverifiedAiDispatchError(DomainError):
    """Raised when an AI dispatch lacks a matching preview_hash confirmation."""

    code = "UNVERIFIED_AI_DISPATCH"
    http_status = 403


class AiDisabledError(DomainError):
    """Raised when any AI call is attempted while the feature is switched off."""

    code = "AI_DISABLED"
    http_status = 403


class AiConfigError(DomainError):
    """Raised when a model slot is missing or configured unsafely."""

    code = "AI_CONFIG_INVALID"
    http_status = 422


class AiBudgetError(DomainError):
    """Raised when a request cannot fit the confirmed token budget."""

    code = "AI_BUDGET_EXCEEDED"
    http_status = 409


class AiDispatchError(DomainError):
    """Raised when a confirmed request failed; carries a category, never the upstream body."""

    code = "AI_DISPATCH_FAILED"
    http_status = 502


class AiContentError(DomainError):
    """Raised when AI copy cannot be reviewed, edited, or published in its current state."""

    code = "AI_CONTENT_NOT_PUBLISHABLE"
    http_status = 409


class AiSampleError(DomainError):
    """Raised when there is not enough material for the requested AI task."""

    code = "AI_INSUFFICIENT_SAMPLE"
    http_status = 422


class GroupDeletionError(DomainError):
    """Raised when deleting a group would drop frozen reports without explicit consent."""

    code = "GROUP_HAS_FROZEN_REPORTS"
    http_status = 409


class FrozenPlanError(DomainError):
    """Raised when attempting to mutate or re-sync a frozen recap plan."""

    code = "FROZEN_PLAN_IMMUTABLE"
    http_status = 409


class InvalidExportTimeError(DomainError):
    """Raised when a confirmed export time is impossible for the import's own records."""

    code = "INVALID_EXPORT_TIME"
    http_status = 422


class ExportTimeLockedError(DomainError):
    """Raised when overriding a file-declared export time without explicit consent."""

    code = "EXPORT_TIME_DECLARED"
    http_status = 409


class InvalidPeriodError(DomainError):
    """Raised when requested comparison periods cannot be resolved from the dataset."""

    code = "INVALID_PERIOD"
    http_status = 422
