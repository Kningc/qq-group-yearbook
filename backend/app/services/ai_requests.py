"""Decides what each kind of AI text reads and turns it into requests. Sends nothing."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import islice
from typing import Any

from app.ai import picker, prompts
from app.ai.pseudonymizer import Pseudonymizer
from app.ai.tokens import estimate_tokens
from app.domain.ai_models import (
    MIN_PERSON_MESSAGES,
    AiKind,
    AiRequest,
    AiSlot,
    AiSlotConfig,
    AiTone,
    PrivacyRisk,
)
from app.domain.errors import AiBudgetError, AiSampleError, DomainError, NotFoundError
from app.domain.ids import DatasetId, MemberKey
from app.domain.moments import moment_span, moment_target
from app.domain.placeholders import member_token
from app.services.ai_config_service import AiConfigService
from app.services.ai_material import AiMaterial, AiMaterialLoader, Excerpt
from app.services.ai_note_service import AiNoteService
from app.services.ai_report_material import ReportMaterial
from app.services.compare_service import CompareService
from app.services.network_service import NetworkEvolutionService

MAX_TARGETS = 80
TERMS_PER_REQUEST = 30
#: Four letters need fewer lines than a portrait.
LETTERS_ROOM = 10_000
_NO_EXCERPT = Excerpt("", {}, ())


@dataclass(frozen=True)
class Draft:
    """One request before it gets a batch id and its hashes. `info` says what it is about."""

    label: str
    request: AiRequest
    info: dict[str, Any] = field(default_factory=dict)
    images: int = 0


@dataclass(frozen=True)
class Prepared:
    label: str
    drafts: list[Draft]
    codes: dict[str, str]


def period_target(a: tuple[date, date], b: tuple[date, date]) -> str:
    """Address of a comparison: the four dates."""
    return "|".join(f"{lo.isoformat()}~{hi.isoformat()}" for lo, hi in (a, b))


def pair_target(a: str, b: str) -> str:
    return "|".join(sorted((a, b)))


def _parse_periods(target: str) -> tuple[tuple[date, date], tuple[date, date]]:
    try:
        a, b = (tuple(date.fromisoformat(d) for d in p.split("~")) for p in target.split("|"))
        return (a[0], a[1]), (b[0], b[1])
    except (ValueError, IndexError):
        raise DomainError("对比的两段时间不正确") from None


class AiRequestBuilder:
    def __init__(
        self,
        *,
        config: AiConfigService,
        material: AiMaterialLoader,
        network: NetworkEvolutionService,
        compare: CompareService,
        notes: AiNoteService,
        report: ReportMaterial,
    ) -> None:
        self._config = config
        self._material = material
        self._network = network
        self._compare = compare
        self._notes = notes
        self._report = report

    def prepare(
        self, dataset_id: str, kind: AiKind, targets: Sequence[str], options: Mapping[str, Any]
    ) -> Prepared:
        """Requests for these targets, one for each, except that words share theirs."""
        wanted = list(dict.fromkeys(t for t in targets if t))
        if len(wanted) > MAX_TARGETS:
            raise DomainError(f"一次最多 {MAX_TARGETS} 项")
        if not wanted and kind not in {AiKind.OVERVIEW, AiKind.TERM}:
            raise DomainError("没有选择要写的内容")
        material = self._material.load(dataset_id)
        if not material.messages:
            raise AiSampleError("这个数据集里没有可以阅读的聊天")
        make = {
            AiKind.MOMENT: self._moments,
            AiKind.PAIR: self._pairs,
            AiKind.MEMBER: self._members,
            AiKind.MBTI: self._letters,
            AiKind.COMPARE: self._comparisons,
            AiKind.OVERVIEW: self._overview,
            AiKind.TERM: self._terms,
            AiKind.REPORT: self._reports,
            AiKind.PAGE: self._pages,
        }.get(kind)
        if make is None:
            raise DomainError("这种内容不能这样生成")
        writer = _Writer(self._config, material, dataset_id, kind, options, self._material)
        label, drafts = make(writer, wanted)
        if not drafts:
            raise AiSampleError("没有足够的聊天内容可以写")
        return Prepared(label, drafts, material.pseudo.codes)

    # ---- single pages --------------------------------------------------------------------

    def _moments(self, w: _Writer, targets: list[str]) -> tuple[str, list[Draft]]:
        messages = w.material.messages
        stamps = [m.ts_ms for m in messages]
        drafts: list[Draft] = []
        for target in dict.fromkeys(moment_target(t) for t in targets):
            span = moment_span(target)
            if span is None:
                raise NotFoundError(f"Event not found: {target}")
            start, end = span
            inside = [i for i, ts in enumerate(stamps) if start <= ts <= end]
            if not inside:
                raise NotFoundError(f"Event not found in this dataset: {target}")
            # A few lines on both sides: a 15-minute window can cut off the opening or punch line.
            lo = picker.around(messages, inside[0], before=8, after=0).start
            hi = picker.around(messages, inside[-1], before=0, after=8).stop
            chosen = picker.pick_span(messages, lo, hi, w.material.cost, room=w.room())
            when = datetime.fromtimestamp(start / 1000, tz=w.material.tz)
            drafts.append(
                w.draft(f"{when:%Y-%m-%d %H:%M} 的聊天", target, excerpt=w.material.excerpt(chosen))
            )
        return f"整理 {len(drafts)} 个名场面", drafts

    def _pairs(self, w: _Writer, targets: list[str]) -> tuple[str, list[Draft]]:
        drafts: list[Draft] = []
        where = {str(m.msg_id): i for i, m in enumerate(w.material.messages)}
        for target in targets:
            a, _, b = target.partition("|")
            low = [k for k in (a, b) if w.said(k) < MIN_PERSON_MESSAGES]
            if low or a == b:
                raise AiSampleError(f"两个人都至少要有 {MIN_PERSON_MESSAGES} 条发言才写得出来")
            pair = self._network.get_pair_comparison(
                DatasetId(w.dataset_id), MemberKey(a), MemberKey(b)
            ).stats
            anchors = sorted(where[str(x)] for x in pair["interaction_msg_ids"] if str(x) in where)
            if not anchors:
                raise AiSampleError("这两个人没有互相 @ 或回复过，没有内容可写")
            chosen = picker.pick(w.material.messages, anchors, w.material.cost, room=w.room())
            drafts.append(
                w.draft(
                    f"{member_token(a)} 和 {member_token(b)}",
                    pair_target(a, b),
                    facts=f"要写的两个人：{member_token(a)} 和 {member_token(b)}",
                    excerpt=w.material.excerpt(chosen),
                )
            )
        return f"写 {len(drafts)} 对搭档", drafts

    def _members(self, w: _Writer, targets: list[str]) -> tuple[str, list[Draft]]:
        drafts = self._people(w, targets, w.room(400))
        return f"写 {len(drafts)} 个人的小传", drafts

    def _letters(self, w: _Writer, targets: list[str]) -> tuple[str, list[Draft]]:
        drafts = self._people(w, targets, min(w.room(400), LETTERS_ROOM))
        return f"测 {len(drafts)} 个人的 MBTI", drafts

    def _people(self, w: _Writer, targets: list[str], room: int) -> list[Draft]:
        """What each of them said, with a little of what was said around it."""
        drafts: list[Draft] = []
        own: dict[str, list[int]] = {t: [] for t in targets}
        for i, m in enumerate(w.material.messages):
            if str(m.member_key) in own and m.clean_text.strip():
                own[str(m.member_key)].append(i)
        for key, mine in own.items():
            if len(mine) < MIN_PERSON_MESSAGES:
                if len(targets) == 1:
                    raise AiSampleError(f"至少要有 {MIN_PERSON_MESSAGES} 条发言才写得出来")
                continue
            # Longer messages say more than "哈哈"; they are read first, spread over the record.
            telling = [i for i in mine if len(w.material.messages[i].clean_text) >= 8] or mine
            chosen = picker.pick(
                w.material.messages, telling, w.material.cost, room=room, before=2, after=3
            )
            drafts.append(
                w.draft(
                    member_token(key),
                    key,
                    facts="\n".join((f"要写的人：{member_token(key)}", *w.habits(key))),
                    excerpt=w.material.excerpt(chosen),
                )
            )
        return drafts

    def _comparisons(self, w: _Writer, targets: list[str]) -> tuple[str, list[Draft]]:
        drafts: list[Draft] = []
        for target in targets:
            custom = _parse_periods(target)
            result = self._compare.compare_periods(
                DatasetId(w.dataset_id), preset="custom", custom=custom
            )
            topics = result.explanation.topics
            cooling = [t.term for t in (topics.cooling if topics else ())][:8]
            rising = [t.term for t in (topics.rising if topics else ())][:8]
            chosen: list[int] = []
            for period, terms in ((result.period_a, cooling), (result.period_b, rising)):
                inside = [
                    i
                    for i, m in enumerate(w.material.messages)
                    if period.start_ts_ms <= m.ts_ms <= period.end_ts_ms
                ]
                if not inside:
                    raise AiSampleError(f"{period.start_date} 到 {period.end_date} 没有人说话")
                about = [i for i in inside if w.mentions(i, terms)]
                anchors = about if len(about) >= 12 else inside
                room = w.room(400) // 2
                chosen += picker.pick(
                    w.material.messages, anchors, w.material.cost, room=room, most=250
                )
            facts = [
                f"前一段：{custom[0][0]} 到 {custom[0][1]}",
                f"后一段：{custom[1][0]} 到 {custom[1][1]}",
                f"后一段说得少了的词：{'、'.join(cooling) or '没有明显的'}",
                f"后一段说得多了的词：{'、'.join(rising) or '没有明显的'}",
            ]
            drafts.append(
                w.draft(
                    f"{custom[0][0]}～{custom[0][1]} 和 {custom[1][0]}～{custom[1][1]}",
                    period_target(*custom),
                    facts="\n".join(facts),
                    excerpt=w.material.excerpt(sorted(set(chosen))),
                )
            )
        return "写两段时间的变化", drafts

    def _overview(self, w: _Writer, _targets: list[str]) -> tuple[str, list[Draft]]:
        """Built on the moments that were already read, so the record is not read twice."""
        moments = sorted(
            (n for n in self._notes.usable(w.dataset_id, AiKind.MOMENT) if not n.hidden),
            key=lambda n: -(n.current.score or 3),
        )[:40]
        if len(moments) < 3:
            raise AiSampleError("先在“事件与名场面”里让 AI 整理几个名场面，再来写群史")
        rows: list[tuple[int, str]] = []
        for n in moments:
            start = (moment_span(n.target_id) or (0, 0))[0]
            day = datetime.fromtimestamp(start / 1000, tz=w.material.tz)
            rows.append((start, f"{day:%Y-%m-%d} {n.current.title}：{n.current.text}"))
        words = [
            n.target_id for n in self._notes.usable(w.dataset_id, AiKind.TERM) if n.current.keep
        ]
        if not words:
            words = [t for t, _why in w.common_terms()]
        facts = [
            f"常说的词：{'、'.join(words[:30])}",
            "发生过的事：",
            *(text for _ts, text in sorted(rows)),
        ]
        return "写群史", [w.draft("群史", "group", facts="\n".join(facts), read=len(rows))]

    def _terms(self, w: _Writer, targets: list[str]) -> tuple[str, list[Draft]]:
        known = dict(w.common_terms())
        terms = targets or list(known)
        found: dict[str, list[int]] = {t: [] for t in terms}
        for i, m in enumerate(w.material.messages):
            for term, hits in found.items():
                if len(hits) < 400 and term in m.clean_text:
                    hits.append(i)
        rows: list[tuple[str, str]] = []
        for term, hits in found.items():
            examples = [hits[k] for k in islice(picker.spread_order(len(hits)), 3)]
            lines = [f"  {w.short(i)}" for i in sorted(examples)]
            rows.append((term, "\n".join((f"{term}（{known.get(term, '')}）", *lines))))
        drafts: list[Draft] = []
        for n in range(0, len(rows), TERMS_PER_REQUEST):
            part = rows[n : n + TERMS_PER_REQUEST]
            ids = {f"t{k:02d}": term for k, (term, _t) in enumerate(part, start=1)}
            listed = [f"{i} {t}" for i, (_term, t) in zip(ids, part, strict=True)]
            drafts.append(
                w.draft(
                    f"第 {n + 1} 到 {n + len(part)} 个词",
                    "",
                    facts="\n".join(listed),
                    info={"terms": ids},
                )
            )
        return f"看 {len(rows)} 个词", drafts

    def _reports(self, w: _Writer, targets: list[str]) -> tuple[str, list[Draft]]:
        sheet = self._report.build(targets[0], w.dataset_id, w.material.pseudo)
        draft = w.draft("这份报告", targets[0], facts=sheet.text, info=sheet.info)
        return "选材和写短评", [draft]

    def _pages(self, w: _Writer, targets: list[str]) -> tuple[str, list[Draft]]:
        """Personal pages of one report; a target is the report and the member."""
        parts = [t.partition("|") for t in targets]
        plan_id, members = parts[0][0], [mk for _plan, _bar, mk in parts]
        if any(plan != plan_id or not mk for plan, _bar, mk in parts):
            raise DomainError("一次只能编同一份报告的个人页")
        said: dict[str, list[int]] = {mk: [] for mk in members}
        for i, m in enumerate(w.material.messages):
            if str(m.member_key) in said:
                said[str(m.member_key)].append(i)

        def examples(member_key: str, term: str) -> list[str]:
            hits = [i for i in said[member_key] if w.mentions(i, [term])]
            return [w.short(hits[k]) for k in sorted(islice(picker.spread_order(len(hits)), 2))]

        sheets = self._report.pages(plan_id, w.dataset_id, members, w.material.pseudo, examples)
        drafts = [
            w.draft(f"{member_token(mk)} 的个人页", target, facts=sheet.text, info=sheet.info)
            for target, mk, sheet in zip(targets, members, sheets, strict=True)
        ]
        return f"编 {len(drafts)} 个人的个人页", drafts


class _Writer:
    """Everything one run shares: material, settings, room, and statistics looked up once."""

    def __init__(
        self,
        config: AiConfigService,
        material: AiMaterial,
        dataset_id: str,
        kind: AiKind,
        options: Mapping[str, Any],
        loader: AiMaterialLoader,
    ) -> None:
        self.material = material
        self.dataset_id = dataset_id
        self._slot: AiSlotConfig = config.require_slot(AiSlot.TEXT)
        self._kind = kind
        self._loader = loader
        self._fingerprint = loader.fingerprint(dataset_id)
        tone = AiTone(options.get("tone") or config.get_settings().tone)
        world = str(options.get("theatre_world") or "").strip() or prompts.DEFAULT_WORLD
        self._system = prompts.system_text(
            kind,
            tone,
            awards=bool(options.get("awards")),
            theatre=self._clean(world) if options.get("theatre") else "",
        )
        self._stats: dict[str, dict[str, Any]] = {}

    @property
    def _pseudo(self) -> Pseudonymizer:
        return self.material.pseudo

    def _clean(self, text: str) -> str:
        """Everything that is not a chat line goes through the same masking."""
        return self._pseudo.outbound(self._pseudo.scrub(text))

    def room(self, reserve: int = 100) -> int:
        """Tokens left for chat text in one request."""
        left = self._slot.max_input_tokens - estimate_tokens(self._system) - reserve
        # The estimate is close, not exact; a reading past this point adds cost, not insight.
        room = min(int(left * 0.93), 24_000)
        if room < 400:
            raise AiBudgetError("单次输入上限太小，放不下一段完整的对话，请在 AI 设置里调高")
        return room

    def draft(
        self,
        label: str,
        target: str,
        *,
        facts: str = "",
        excerpt: Excerpt = _NO_EXCERPT,
        info: Mapping[str, Any] | None = None,
        read: int | None = None,
    ) -> Draft:
        clean = "\n".join(self._pseudo.scrub(line) for line in facts.split("\n")) if facts else ""
        risks: list[PrivacyRisk] = [*self._pseudo.risks(clean), *excerpt.risks]
        user = "\n\n".join(p for p in (self._pseudo.outbound(clean), excerpt.text) if p)
        if estimate_tokens(user) > self._slot.max_input_tokens:
            raise AiBudgetError("内容放不进单次输入上限，请在 AI 设置里调高")
        request = prompts.text_request(
            self._slot,
            kind=self._kind,
            system=self._system,
            user=user,
            fingerprint=self._fingerprint,
        ).model_copy(update={"evidence": excerpt.evidence, "risks": tuple(dict.fromkeys(risks))})
        details = {
            "target": target,
            "read": len(excerpt.evidence) if read is None else read,
            **(info or {}),
        }
        return Draft(self._pseudo.scrub(label), request, details)

    # ---- statistics ----------------------------------------------------------------------

    def stats(self, metric_id: str) -> dict[str, Any]:
        if metric_id not in self._stats:
            self._stats |= {metric_id: {}} | self._loader.metrics(self.dataset_id, [metric_id])
        return self._stats[metric_id]

    def _profile(self, member_key: str) -> dict[str, Any]:
        rows = self.stats("person.profiles").get("profiles") or []
        return next((p for p in rows if str(p.get("member_key")) == member_key), {})

    def said(self, member_key: str) -> int:
        return int(self._profile(member_key).get("valid_message_count", 0))

    def habits(self, member_key: str) -> Iterable[str]:
        members = self.stats("word.habit").get("members") or []
        mine: dict[str, Any] = next(
            (m for m in members if str(m.get("member_key")) == member_key), {}
        )
        words = [str(t["term"]) for t in (mine.get("terms") or [])[:12]]
        if words:
            yield f"比别人说得多的词：{'、'.join(words)}"
        hour = self._profile(member_key).get("peak_hour")
        if hour is not None:
            yield f"最常出现的时间：{int(hour)} 点左右"

    def common_terms(self) -> list[tuple[str, str]]:
        """Words and phrases offered on the topics page and in reports, with what is known."""
        rows: dict[str, str] = {}
        for w in (self.stats("word.overview").get("cloud") or [])[:80]:
            rows[str(w["term"])] = "常用词"
        for m in self.stats("meme.overview").get("hot") or []:
            text = str(m.get("text", "")).strip()
            if 0 < len(text) <= 12 and len(rows) < 120:
                rows.setdefault(text, "整句重复")
        # A word that is somebody's name would reach the model as a code and explain nothing.
        return [(t, why) for t, why in rows.items() if self._pseudo.scrub(t) == t]

    def mentions(self, i: int, terms: Sequence[str]) -> bool:
        text = self.material.messages[i].clean_text
        return any(t in text for t in terms)

    def short(self, i: int) -> str:
        line = self.material.line(i)
        who = member_token(str(self.material.messages[i].member_key))
        if len(line) > 60 and "{{" not in line:
            line = f"{line[:60]}…"
        return f"{who}：{line}"
