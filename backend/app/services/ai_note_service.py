"""AI notes: storing what came back, showing it with today's names, and changing it by hand."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.ai.answers import Reader
from app.ai.pseudonymizer import Pseudonymizer
from app.ai.transcript import read_back
from app.domain.ai_models import (
    AiBatch,
    AiKind,
    AiNote,
    AiNoteVersion,
    AiRun,
    note_scope,
)
from app.domain.entities import Dataset
from app.domain.enums import DisplayMode
from app.domain.errors import NotFoundError
from app.domain.ids import GroupId, MemberKey
from app.domain.moments import moment_span
from app.domain.placeholders import MEMBER_PLACEHOLDER_RE, member_token
from app.governance.identity import IdentityPresenter
from app.services.ai_material import AiMaterialLoader
from app.storage.repos.ai_captions import SqliteVlmCaptionRepository
from app.storage.repos.ai_notes import SqliteAiNoteRepository
from app.storage.repos.members import SqliteMemberRepository

#: Kinds a report takes over from the pages.
#: The block of a personal page whose words get a comment each.
PERSONAL_WORDS = "personal-vocab/words"

REPORT_KINDS = (
    AiKind.MOMENT,
    AiKind.MEMBER,
    AiKind.MBTI,
    AiKind.PAIR,
    AiKind.TERM,
    AiKind.OVERVIEW,
)


@dataclass(frozen=True)
class NoteView:
    """A note with every member code turned into the name used on this machine."""

    note: AiNote
    shown: AiNoteVersion
    senders: tuple[str, ...]


def _now_ms() -> int:
    return int(time.time() * 1000)


def _namer(names: IdentityPresenter) -> Callable[[str], str]:
    def name(match: re.Match[str]) -> str:
        return str(names.resolve(MemberKey(match.group(1)), DisplayMode.WORKBENCH))

    return lambda raw: MEMBER_PLACEHOLDER_RE.sub(name, raw)


def fits(note: AiNote, ds: Dataset) -> bool:
    """A note shows up only where everything it was written from belongs to the dataset."""
    if not set(note.import_ids) <= {str(i) for i in ds.import_ids}:
        return False
    span = moment_span(note.target_id) if note.kind == AiKind.MOMENT else None
    if span is not None:
        start, end = ds.start_ts_ms, ds.end_ts_ms
        return (start is None or start <= span[0]) and (end is None or span[1] <= end)
    return note.scope == note_scope(note.kind, (ds.start_ts_ms, ds.end_ts_ms))


class AiNoteService:
    def __init__(
        self,
        *,
        repo: SqliteAiNoteRepository,
        captions: SqliteVlmCaptionRepository,
        material: AiMaterialLoader,
        members: SqliteMemberRepository,
    ) -> None:
        self._repo = repo
        self._captions = captions
        self._material = material
        self._members = members

    # ---- reading -------------------------------------------------------------------------

    def usable(self, dataset_id: str, kind: AiKind) -> list[AiNote]:
        ds, _group = self._material.dataset_and_group(dataset_id)
        return [n for n in self._repo.list_notes(str(ds.group_id), (kind,)) if fits(n, ds)]

    def captions(self, group_id: str) -> dict[str, str]:
        return {c.md5: c.caption for c in reversed(self._captions.list_captions(group_id))}

    def views(self, dataset_id: str, kinds: Collection[AiKind] = ()) -> list[NoteView]:
        ds, _group = self._material.dataset_and_group(dataset_id)
        notes = [n for n in self._repo.list_notes(str(ds.group_id), kinds) if fits(n, ds)]
        return self._present(dataset_id, notes)

    def namer(self, dataset_id: str) -> Callable[[str], str]:
        """Replaces member placeholders by the names used on this machine."""
        return _namer(IdentityPresenter(self._material.members(dataset_id)))

    def group_namer(self, group_id: str) -> Callable[[str], str]:
        return _namer(IdentityPresenter(self._members.list_members(GroupId(group_id))))

    def _present(self, dataset_id: str, notes: Sequence[AiNote]) -> list[NoteView]:
        text = self.namer(dataset_id)

        def deep(value: Any) -> Any:
            if isinstance(value, str):
                return text(value)
            if isinstance(value, dict):
                return {k: deep(v) for k, v in value.items()}
            return [deep(v) for v in value] if isinstance(value, list) else value

        return [
            NoteView(
                note=n,
                shown=n.current.model_copy(
                    update={
                        "title": text(n.current.title),
                        "text": text(n.current.text),
                        "quip": text(n.current.quip),
                        "quotes": tuple(
                            q.model_copy(update={"text": text(q.text)}) for q in n.current.quotes
                        ),
                        "data": deep(n.current.data),
                    }
                ),
                senders=tuple(
                    text(member_token(q.member_key)) if q.member_key else ""
                    for q in n.current.quotes
                ),
            )
            for n in notes
        ]

    def for_report(self, ds: Dataset) -> dict[str, dict[str, Any]]:
        """`{kind: {target: words}}` as a report snapshot keeps it."""
        out: dict[str, dict[str, Any]] = {}
        for n in self._repo.list_notes(str(ds.group_id), REPORT_KINDS):
            if fits(n, ds) and not n.hidden:
                words = n.current.model_dump(mode="json", exclude={"edited"})
                out.setdefault(n.kind.value, {})[n.target_id] = words
        return out

    # ---- answers -------------------------------------------------------------------------

    def store(self, run: AiRun, batch: AiBatch, raw: str) -> int:
        """Check one answer and put it where it belongs. Raises `UnusableAnswerError`."""
        members = self._material.members(run.dataset_id)
        source = read_back(batch.request, Pseudonymizer(members, codes=run.context.get("codes")))
        reader = Reader(source)
        kind = run.mode
        versions: Mapping[str, AiNoteVersion]
        if kind == AiKind.TERM:
            versions = reader.terms(raw, batch.info["terms"])
        elif kind == AiKind.REPORT:
            data = reader.report(
                raw,
                blocks={k: (b["ids"], int(b["most"])) for k, b in batch.info["blocks"].items()},
                chapters=batch.info["chapters"],
                people=batch.info["people"],
                real_texts=lambda: self._all_texts(run.dataset_id),
            )
            versions = {str(batch.info["target"]): AiNoteVersion(data=data)}
        elif kind == AiKind.MBTI:
            versions = {str(batch.info["target"]): reader.mbti(raw)}
        elif kind == AiKind.PAGE:
            data = reader.page(
                raw,
                blocks={k: (b["ids"], int(b["most"])) for k, b in batch.info["blocks"].items()},
                chapters=batch.info["chapters"],
                words=PERSONAL_WORDS,
            )
            versions = {str(batch.info["target"]): AiNoteVersion(data=data)}
        else:
            versions = {str(batch.info["target"]): reader.note(raw, kind)}
        notes = []
        for target, version in versions.items():
            window = (run.scope["start_ts_ms"], run.scope["end_ts_ms"])
            old = self._repo.get(run.group_id, kind, target, note_scope(kind, window))
            notes.append(
                AiNote(
                    group_id=run.group_id,
                    kind=kind,
                    target_id=target,
                    current=version,
                    previous=old.current if old is not None else None,
                    import_ids=tuple(run.scope["import_ids"]),
                    window=window,
                    read_messages=int(batch.info.get("read") or 0),
                    model=batch.request.model,
                    updated_at_ms=_now_ms(),
                )
            )
        self._repo.save_many(notes)
        return len(notes)

    def _all_texts(self, dataset_id: str) -> list[str]:
        material = self._material.load(dataset_id)
        return [m.clean_text for m in material.messages if m.clean_text]

    # ---- changes by hand -----------------------------------------------------------------

    def change(
        self,
        dataset_id: str,
        kind: AiKind,
        target_id: str,
        *,
        title: str | None = None,
        text: str | None = None,
        quip: str | None = None,
        keep: bool | None = None,
        hidden: bool | None = None,
        undo: bool = False,
    ) -> NoteView:
        """Edit the words, take the last change back, or switch between AI and the original."""
        ds, _group = self._material.dataset_and_group(dataset_id)
        scope = note_scope(kind, (ds.start_ts_ms, ds.end_ts_ms))
        note = self._repo.get(str(ds.group_id), kind, target_id, scope)
        if note is None or not fits(note, ds):
            raise NotFoundError("这条 AI 内容已经不在了")
        changes: dict[str, Any] = {}
        if undo and note.previous is not None:
            changes = {"current": note.previous, "previous": note.current}
        words = {"title": title, "text": text, "quip": quip}
        typed: dict[str, Any] = {}
        if any(v is not None for v in words.values()):
            # Names typed by hand become placeholders, so renames and hiding still apply.
            pseudo = Pseudonymizer(self._material.members(dataset_id))
            typed = {k: pseudo.scrub(v.strip()) for k, v in words.items() if v is not None}
        if keep is not None:
            typed["keep"] = keep
        if typed:
            changed = note.current.model_copy(update={**typed, "edited": True})
            if changed != note.current:
                changes = {"current": changed, "previous": note.current}
        if hidden is not None:
            changes["hidden"] = hidden
        note = note.model_copy(update={**changes, "updated_at_ms": _now_ms()})
        self._repo.save_many([note])
        return self._present(dataset_id, [note])[0]

    def clear(self, group_id: str) -> int:
        """Forget everything the AI wrote about a group. Reports keep what they contain."""
        return self._repo.clear(group_id)
