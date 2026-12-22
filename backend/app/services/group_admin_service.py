"""Complete removal of one group: messages, reports, AI data, captions, jobs, thumbnails."""

from __future__ import annotations

from app.domain.errors import GroupDeletionError, NotFoundError
from app.domain.ids import GroupId
from app.storage.repos.group_purge import SqliteGroupPurger
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.thumbnail_cache import BoundedThumbnailCache


class GroupAdminService:
    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        purger: SqliteGroupPurger,
        thumbnail_cache: BoundedThumbnailCache,
    ) -> None:
        self._groups = group_repo
        self._purger = purger
        self._thumbnails = thumbnail_cache

    def delete_group(self, group_id: GroupId, *, delete_frozen_plans: bool = False) -> int:
        """Remove a group completely. Returns how many frozen reports went with it."""
        if self._groups.get_group(group_id) is None:
            raise NotFoundError(f"Group not found: {group_id}")
        frozen = self._purger.count_frozen_reports(group_id)
        if frozen and not delete_frozen_plans:
            raise GroupDeletionError(
                f"这个群还有 {frozen} 份冻结报告。请先导出，或明确选择一并删除",
                details={"frozen_reports": frozen},
            )
        self._purger.delete_group(group_id)
        self._thumbnails.clear()  # entries are hashed, so they cannot be told apart by group
        return frozen
