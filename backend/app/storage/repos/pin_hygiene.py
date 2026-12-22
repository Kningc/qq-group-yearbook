"""Remove pinned excerpts whose underlying message text left their dataset (ADR-004 §2.4)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

import orjson

from app.storage.repos.reconcile import effective_variants


@dataclass(frozen=True)
class PinVariantSnapshot:
    """Variant hashes a pin's referenced messages resolved to before a source or scope change."""

    pin_id: str
    dataset_id: str
    msg_ids: tuple[str, ...]
    start_ts_ms: int
    end_ts_ms: int
    variants: dict[str, str]


@dataclass(frozen=True)
class _Scope:
    import_ids: list[str]
    start_ts_ms: int | None
    end_ts_ms: int | None

    def variants(
        self, conn: sqlite3.Connection, group_id: str, msg_ids: tuple[str, ...]
    ) -> dict[str, str]:
        return effective_variants(
            conn,
            group_id,
            self.import_ids,
            msg_ids,
            start_ts_ms=self.start_ts_ms,
            end_ts_ms=self.end_ts_ms,
        )

    def excludes(self, start_ts_ms: int, end_ts_ms: int) -> bool:
        """True when the whole pinned span lies outside the dataset window."""
        return (self.start_ts_ms is not None and end_ts_ms < self.start_ts_ms) or (
            self.end_ts_ms is not None and start_ts_ms > self.end_ts_ms
        )


def _scopes(conn: sqlite3.Connection, group_id: str) -> dict[str, _Scope]:
    return {
        str(r["dataset_id"]): _Scope(
            [str(i) for i in orjson.loads(str(r["import_ids_json"] or "[]"))],
            r["start_ts_ms"],
            r["end_ts_ms"],
        )
        for r in conn.execute(
            """
            SELECT dataset_id, import_ids_json, start_ts_ms, end_ts_ms
            FROM datasets WHERE group_id = ?
            """,
            (group_id,),
        )
    }


def capture_pin_variants(conn: sqlite3.Connection, group_id: str) -> list[PinVariantSnapshot]:
    """Record which concrete variant every pinned message currently shows."""
    scopes = _scopes(conn, group_id)
    snapshots: list[PinVariantSnapshot] = []
    for r in conn.execute(
        """
        SELECT pin_id, dataset_id, anchor_msg_id, msg_ids_json, start_ts_ms, end_ts_ms
        FROM pinned_highlights WHERE group_id = ?
        """,
        (group_id,),
    ).fetchall():
        ids = {str(x) for x in orjson.loads(str(r["msg_ids_json"] or "[]"))}
        if r["anchor_msg_id"] is not None:
            ids.add(str(r["anchor_msg_id"]))
        ds_id = str(r["dataset_id"])
        msg_ids = tuple(sorted(ids))
        scope = scopes.get(ds_id)
        snapshots.append(
            PinVariantSnapshot(
                pin_id=str(r["pin_id"]),
                dataset_id=ds_id,
                msg_ids=msg_ids,
                start_ts_ms=int(r["start_ts_ms"]),
                end_ts_ms=int(r["end_ts_ms"]),
                variants=scope.variants(conn, group_id, msg_ids) if scope is not None else {},
            )
        )
    return snapshots


def purge_stale_pins(
    conn: sqlite3.Connection, group_id: str, baseline: list[PinVariantSnapshot]
) -> int:
    """Delete pins whose messages left the dataset scope or now show a different variant."""
    scopes = _scopes(conn, group_id)
    purged = 0
    for snap in baseline:
        scope = scopes.get(snap.dataset_id)
        if scope is None:
            continue  # the dataset is gone and its pins cascaded with it
        if snap.msg_ids:
            current = scope.variants(conn, group_id, snap.msg_ids)
            stale = current != snap.variants or len(current) != len(snap.msg_ids)
        else:
            stale = scope.excludes(snap.start_ts_ms, snap.end_ts_ms)
        if stale:
            purged += conn.execute(
                "DELETE FROM pinned_highlights WHERE pin_id = ?", (snap.pin_id,)
            ).rowcount
    return purged
