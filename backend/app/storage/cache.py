"""Zstd-compressed SQLite derived metric cache with precise version-based invalidation."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Any

import orjson

from app.domain.enums import MetricLayer
from app.domain.ids import DatasetId, GroupId
from app.domain.metrics import MetricResult
from app.storage.codec import compress_bytes, decompress_bytes
from app.storage.db import SqliteDatabase


@dataclass(frozen=True)
class CacheKeySpec:
    """Canonical key parameters determining a derived metric cache entry."""

    group_id: GroupId
    dataset_id: DatasetId
    metric_id: str
    scope: str
    depends_on_bot_roster: bool
    layer: MetricLayer
    dataset_scope_hash: str
    algorithm_version: str
    lexicon_version: int
    bot_roster_version: int
    timezone: str
    filter_hash: str
    depends_on_lexicon: bool = False

    def digest(self) -> str:
        # Only metrics declaring depends_on_lexicon=True vary with lexicon_version;
        # non-bot scope=all metrics are unaffected by bot_roster_version;
        # identity_version never enters numeric cache keys.
        eff_lex = self.lexicon_version if self.depends_on_lexicon else 0
        eff_bot = (
            self.bot_roster_version if (self.depends_on_bot_roster or self.scope != "all") else 0
        )
        payload = {
            "dataset_id": str(self.dataset_id),
            "metric_id": self.metric_id,
            "scope": self.scope,
            "dataset_scope_hash": self.dataset_scope_hash,
            "algorithm_version": self.algorithm_version,
            "lexicon_version": eff_lex,
            "bot_roster_version": eff_bot,
            "timezone": self.timezone,
            "filter_hash": self.filter_hash,
        }
        raw = orjson.dumps(payload, option=orjson.OPT_SORT_KEYS)
        return hashlib.sha256(raw).hexdigest()


class SqliteMetricCache:
    """Persistent Zstd metric cache obeying the exact DAG invalidation matrix."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db
        self.hits = 0
        self.misses = 0

    def reset_stats(self) -> None:
        self.hits = 0
        self.misses = 0

    def get(self, key_spec: CacheKeySpec) -> MetricResult[Any] | None:
        digest = key_spec.digest()
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT payload_zstd FROM metric_cache WHERE cache_key = ?",
                (digest,),
            ).fetchone()
        if row is None:
            self.misses += 1
            return None
        self.hits += 1
        raw = decompress_bytes(bytes(row["payload_zstd"]))
        data = orjson.loads(raw)
        return MetricResult[Any].model_validate(data)

    def put(self, key_spec: CacheKeySpec, result: MetricResult[Any]) -> None:
        digest = key_spec.digest()
        raw = orjson.dumps(result.model_dump(mode="json"))
        blob = compress_bytes(raw)
        now_ms = int(time.time() * 1000)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO metric_cache(
                    cache_key, group_id, dataset_id, metric_id, scope,
                    depends_on_bot_roster, depends_on_lexicon, layer, dataset_scope_hash,
                    algorithm_version, lexicon_version, bot_roster_version,
                    timezone, filter_hash, payload_zstd, created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    digest,
                    str(key_spec.group_id),
                    str(key_spec.dataset_id),
                    key_spec.metric_id,
                    key_spec.scope,
                    int(key_spec.depends_on_bot_roster),
                    int(key_spec.depends_on_lexicon),
                    key_spec.layer.value,
                    key_spec.dataset_scope_hash,
                    key_spec.algorithm_version,
                    key_spec.lexicon_version,
                    key_spec.bot_roster_version,
                    key_spec.timezone,
                    key_spec.filter_hash,
                    blob,
                    now_ms,
                ),
            )

    def invalidate_for_group_import_change(self, group_id: GroupId) -> int:
        """Invalidate all cached metrics for datasets in `group_id` after import add/delete."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM metric_cache WHERE group_id = ?",
                (str(group_id),),
            )
            return cur.rowcount

    def invalidate_for_bot_roster_change(self, group_id: GroupId) -> int:
        """Invalidate ONLY bot-dependent metrics and human_only/bot_human/bot_bot scopes.

        Preserves `scope='all'` caches where `depends_on_bot_roster = 0`.
        """
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                DELETE FROM metric_cache
                WHERE group_id = ?
                  AND (
                      depends_on_bot_roster = 1
                      OR scope IN ('human_only', 'bot_human', 'bot_bot')
                  )
                """,
                (str(group_id),),
            )
            return cur.rowcount

    def invalidate_for_lexicon_change(self, group_id: GroupId) -> int:
        """Invalidate ONLY caches marked `depends_on_lexicon = 1`, keeping all others intact."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                DELETE FROM metric_cache
                WHERE group_id = ? AND depends_on_lexicon = 1
                """,
                (str(group_id),),
            )
            return cur.rowcount

    def invalidate_for_identity_change(self, group_id: GroupId) -> int:
        """Identity/display-name changes require ZERO numeric metric recomputation."""
        _ = group_id
        return 0

    def count_entries(self, group_id: GroupId | None = None) -> int:
        with self._db.read_connection() as conn:
            if group_id is None:
                row = conn.execute("SELECT COUNT(*) FROM metric_cache").fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) FROM metric_cache WHERE group_id = ?",
                    (str(group_id),),
                ).fetchone()
            return int(row[0]) if row is not None else 0
