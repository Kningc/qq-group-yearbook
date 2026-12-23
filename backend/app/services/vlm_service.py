"""Optional captions for local images. Reads statistics to list candidates, never writes them."""

from __future__ import annotations

import base64
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.ai import images as pictures
from app.ai.answers import read_images
from app.ai.prompts import image_request
from app.ai.pseudonymizer import Pseudonymizer
from app.domain.ai_models import AiBatch, AiRun, AiSlot, VlmCaption
from app.domain.errors import AiSampleError, DomainError, NotFoundError
from app.domain.ids import GroupId
from app.services.ai_config_service import AiConfigService
from app.services.ai_material import AiMaterialLoader
from app.services.ai_requests import Draft, Prepared
from app.storage.repos.ai_captions import SqliteVlmCaptionRepository
from app.storage.repos.assets import SqliteAssetRepository
from app.storage.repos.groups import SqliteGroupRepository


@dataclass(frozen=True)
class VlmCandidate:
    md5: str
    kind: str  # sticker | photo
    count: int
    has_local: bool
    caption: str | None
    meme_tag: str | None


class VlmService:
    def __init__(
        self,
        *,
        config: AiConfigService,
        material: AiMaterialLoader,
        caption_repo: SqliteVlmCaptionRepository,
        asset_repo: SqliteAssetRepository,
        group_repo: SqliteGroupRepository,
    ) -> None:
        self._config = config
        self._material = material
        self._captions = caption_repo
        self._assets = asset_repo
        self._groups = group_repo

    # ---- browsing and cache --------------------------------------------------------------

    def candidates(self, dataset_id: str) -> list[VlmCandidate]:
        """Popular images of the dataset, unique by MD5."""
        ds, _group = self._material.dataset_and_group(dataset_id)
        group_id = str(ds.group_id)
        metrics = self._material.metrics(dataset_id, ("emote.overview", "media.overview"))

        def data(mid: str) -> dict[str, Any]:
            return metrics.get(mid) or {}

        rows: dict[str, tuple[str, int]] = {}
        stickers = (data("emote.overview").get("pack") or {}).get("top_stickers") or []
        for kind, items in (
            ("sticker", stickers),
            ("photo", data("media.overview").get("top_photos") or []),
        ):
            for item in items:
                rows.setdefault(str(item["md5"]).lower(), (kind, int(item["count"])))
        local = self._assets.resolve_batch_availability(GroupId(group_id), list(rows))
        known = {c.md5: c for c in reversed(self._captions.list_captions(group_id))}
        return [
            VlmCandidate(
                md5=md5,
                kind=kind,
                count=count,
                has_local=local.get(md5, (False, False))[0],
                caption=known[md5].caption if md5 in known else None,
                meme_tag=known[md5].meme_tag if md5 in known else None,
            )
            for md5, (kind, count) in rows.items()
        ]

    def require_group(self, group_id: str) -> None:
        if self._groups.get_group(GroupId(group_id)) is None:
            raise NotFoundError(f"Group not found: {group_id}")

    def clear(self, group_id: str) -> int:
        self.require_group(group_id)
        return self._captions.clear(group_id)

    # ---- requests ------------------------------------------------------------------------

    def _prepare(self, group_id: str, md5: str) -> pictures.PreparedImage | None:
        path = self._assets.resolve_local_path(GroupId(group_id), md5)
        return pictures.prepare_image(md5, Path(path).read_bytes()) if path else None

    def prepare(self, dataset_id: str, md5s: Sequence[str]) -> Prepared:
        """Requests for every selected image that has no caption by this model yet."""
        config = self._config.require_slot(AiSlot.VISION)
        ds, _group = self._material.dataset_and_group(dataset_id)
        group_id = str(ds.group_id)
        unique = list(dict.fromkeys(m.strip().lower() for m in md5s if m.strip()))
        known = self._captions.group_image_md5s(group_id)
        foreign = [m for m in unique if m not in known]
        if foreign:
            raise NotFoundError(f"图片不属于这个群：{foreign[0][:12]}")
        cached = {
            c.md5 for c in self._captions.list_captions(group_id) if c.model_id == config.model
        }
        todo = [m for m in unique if m not in cached]
        if len(todo) > pictures.MAX_IMAGES_PER_RUN:
            raise DomainError(f"一次最多识别 {pictures.MAX_IMAGES_PER_RUN} 张图片")
        images = [p for m in todo if (p := self._prepare(group_id, m)) is not None]
        if not images:
            raise AiSampleError("所选图片都已有说明，或本地没有可用的文件")
        fingerprint = self._material.fingerprint(dataset_id)
        size = pictures.IMAGES_PER_REQUEST
        parts = [images[i : i + size] for i in range(0, len(images), size)]
        drafts = [
            Draft(
                f"第 {i} 组图片",
                image_request(config, [p.asset_hash for p in part], fingerprint=fingerprint),
                {"target": "", "md5s": [p.md5 for p in part]},
                images=len(part),
            )
            for i, part in enumerate(parts, start=1)
        ]
        return Prepared(f"给 {len(images)} 张图写说明", drafts, {})

    # ---- execution hooks -----------------------------------------------------------------

    def load_assets(self, run: AiRun, batch: AiBatch) -> dict[str, bytes]:
        """Encode the images again; the gateway rejects any byte that differs."""
        images = (self._prepare(run.group_id, m) for m in batch.info.get("md5s", []))
        return {p.asset_hash: p.data for p in images if p is not None}

    def preview_images(self, run: AiRun, batch: AiBatch) -> list[dict[str, str]]:
        """The bytes themselves, so what the user sees is what will be sent."""
        assets = self.load_assets(run, batch)
        return [
            {
                "md5": md5,
                "asset_hash": digest,
                "data_uri": (
                    f"data:image/jpeg;base64,{base64.b64encode(assets[digest]).decode()}"
                    if digest in assets
                    else ""
                ),
            }
            for md5, digest in zip(
                batch.info.get("md5s", []), batch.request.asset_hashes, strict=False
            )
        ]

    def store(self, run: AiRun, batch: AiBatch, raw: str) -> int:
        """Write captions to their own table. Raises `UnusableAnswerError`."""
        md5s = [str(m) for m in batch.info.get("md5s", [])]
        pseudo = Pseudonymizer(self._material.members(run.dataset_id))
        captions = read_images(raw, md5s, pseudo)
        now = int(time.time() * 1000)
        hashes = dict(zip(md5s, batch.request.asset_hashes, strict=True))
        self._captions.save_many(
            [
                VlmCaption(
                    group_id=run.group_id,
                    md5=md5,
                    model_id=batch.request.model,
                    caption=caption,
                    meme_tag=tag,
                    asset_hash=hashes[md5],
                    created_at_ms=now,
                )
                for md5, (caption, tag) in captions.items()
            ]
        )
        return len(captions)
