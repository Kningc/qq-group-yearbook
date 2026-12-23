"""Reads and checks model answers. Nothing gets stored that this module did not let through."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.ai.pseudonymizer import CODE_RE, Pseudonymizer
from app.domain.ai_models import AiKind, AiNoteVersion, AiQuote
from app.domain.errors import AiDispatchError
from app.domain.mbti import MBTI_AXES, MBTI_NAMES
from app.domain.placeholders import (
    ANY_PLACEHOLDER_RE,
    MEMBER_PLACEHOLDER_RE,
    STAT_PLACEHOLDER_RE,
    strip_placeholders,
)
from app.governance.contact_scrub import contains_contact, normalize_width

#: Shorter words in quotation marks are names and expressions, not somebody's sentence.
MIN_INLINE_QUOTE = 6
#: An invented line may not repeat this many characters of a real message.
FICTION_OVERLAP = 8
MAX_TITLE, MAX_QUIP, MAX_TEXT = 40, 90, 1_600

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_ID_RE = re.compile(r"[（(\[【]?(?<![A-Za-z0-9])m\d{4}(?!\d)(?:[、,，\s]+m\d{4}(?!\d))*[）)\]】]?")
_REPLY_RE = re.compile(r"^\[回复 [^\]]*\]\s*")
_QUOTED_RE = re.compile(r"[「『“\"]([^「」『』“”\"]{1,400})[」』”\"]")
_EDGE_PUNCT = "，。！？；：、…,.!?;:~～ \"'“”‘’「」『』"


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore", coerce_numbers_to_str=True)

    @field_validator("*", mode="before")
    @classmethod
    def _null_is_default(cls, value: Any, info: Any) -> Any:
        if value is None and info.field_name is not None:
            return cls.model_fields[info.field_name].get_default(call_default_factory=True)
        return value


class _Quote(_Loose):
    id: str = ""
    text: str = ""


class NoteOut(_Loose):
    title: str = ""
    text: str = ""
    quip: str = ""
    quotes: list[_Quote] = Field(default_factory=list)
    score: float | None = None


class _Term(_Loose):
    id: str = ""
    keep: bool = True
    text: str = ""
    quip: str = ""


class _Terms(_Loose):
    terms: list[_Term] = Field(default_factory=list)


class _Letter(_Loose):
    letter: str = ""
    text: str = ""


class _Mbti(_Loose):
    axes: list[_Letter] = Field(default_factory=list)
    text: str = ""
    quip: str = ""


class _Award(_Loose):
    title: str = ""
    member: str = ""
    text: str = ""


class _Line(_Loose):
    speaker: str = ""
    text: str = ""


class _Theatre(_Loose):
    title: str = ""
    setting: str = ""
    lines: list[_Line] = Field(default_factory=list)


class _Report(_Loose):
    picks: dict[str, list[str]] = Field(default_factory=dict)
    quips: dict[str, str] = Field(default_factory=dict)
    epilogue: str = ""
    awards: list[_Award] = Field(default_factory=list)
    theatre: _Theatre | None = None


class _Page(_Loose):
    picks: dict[str, list[str]] = Field(default_factory=dict)
    quips: dict[str, str] = Field(default_factory=dict)
    remarks: dict[str, str] = Field(default_factory=dict)
    epilogue: str = ""


class _Image(_Loose):
    image: str = ""
    caption: str = ""
    tag: str = ""


class _Images(_Loose):
    images: list[_Image] = Field(default_factory=list)


OutT = TypeVar("OutT", bound=BaseModel)


class UnusableAnswerError(Exception):
    """The answer has the right shape but cannot be shown; `problems` tells the model why."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = list(problems)


def parse_json(raw: str, model: type[OutT]) -> OutT:
    """Parse one JSON object, accepting a surrounding code fence but nothing else."""
    text = raw.strip()
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    try:
        return model.model_validate(json.loads(fence.group(1) if fence else text))
    except (ValueError, ValidationError):
        raise AiDispatchError(
            "模型没有按要求的结构输出", details={"category": "INVALID_MODEL_OUTPUT"}
        ) from None


def normalize_quote(text: str) -> str:
    """Ignore width, case, spacing, and edge punctuation; inner punctuation still counts."""
    return re.sub(r"\s+", "", normalize_width(text)).lower().strip(_EDGE_PUNCT)


@dataclass(frozen=True)
class Source:
    """What the model was given: the only things it may quote or take numbers from."""

    pseudo: Pseudonymizer
    #: Message id -> canonical text, author, and time label of every message in the request.
    messages: Mapping[str, tuple[str, str, str]]
    #: Task-local id -> message id.
    evidence: Mapping[str, str]
    #: The rest of the user text, for numbers that stand outside of messages.
    facts: str = ""
    _norm: dict[str, str] = field(default_factory=dict)

    def says(self, msg_id: str, quote: str) -> bool:
        if msg_id not in self.messages:
            return False
        if msg_id not in self._norm:
            self._norm[msg_id] = normalize_quote(self.messages[msg_id][0])
        needle = normalize_quote(quote)
        return bool(needle) and needle in self._norm[msg_id]

    def anyone_says(self, quote: str) -> bool:
        return any(self.says(mid, quote) for mid in self.messages)

    def numbers(self) -> set[str]:
        texts = [strip_placeholders(t) for t, _who, _when in self.messages.values()]
        times = [when for _t, _who, when in self.messages.values()]
        found = _NUMBER_RE.findall(normalize_width("\n".join((*texts, *times, self.facts))))
        return {n.lstrip("0") or "0" for n in found}


class Reader:
    """Turns one answer into text that may be stored and shown."""

    def __init__(self, source: Source) -> None:
        self._src = source
        self._problems: list[str] = []
        self._numbers = source.numbers()

    def _text(self, raw: str, name: str, limit: int) -> str:
        """Canonical text. Harmless slips are repaired, the rest is noted as a problem."""
        text = self._src.pseudo.inbound(_ID_RE.sub("", raw).strip())
        text = _QUOTED_RE.sub(self._quoted, text)
        bare = strip_placeholders(text)
        for token in ANY_PLACEHOLDER_RE.finditer(text):
            if not MEMBER_PLACEHOLDER_RE.fullmatch(token.group(0)):
                self._note("不要写 {{ }} 这样的标记")
        for code in dict.fromkeys(m.group(0) for m in CODE_RE.finditer(bare)):
            self._note(f"{name} 提到了 {code}，材料里没有这个人")
        if contains_contact(bare, self._src.pseudo.accounts):
            self._note(f"{name} 里有账号或联系方式，去掉")
        for number in dict.fromkeys(_NUMBER_RE.findall(normalize_width(bare))):
            if (number.lstrip("0") or "0") not in self._numbers:
                self._note(f"{name} 里的数字 {number} 在材料里没有出现过，去掉或换个说法")
        if len(bare) > limit:
            self._note(f"{name} 太长，控制在 {limit} 个字以内")
        return text

    def _quoted(self, match: re.Match[str]) -> str:
        """Quotation marks promise somebody's own words; without a source they are taken off."""
        inner = match.group(1)
        if len(normalize_quote(inner)) < MIN_INLINE_QUOTE or self._src.anyone_says(inner):
            return match.group(0)
        return inner

    def _note(self, problem: str) -> None:
        if problem not in self._problems:
            self._problems.append(problem)

    def _settle(self) -> None:
        if self._problems:
            raise UnusableAnswerError(self._problems)

    def _quotes(self, rows: Sequence[_Quote], most: int) -> tuple[AiQuote, ...]:
        """Only words the message really contains. Anything else is dropped without a word."""
        out: list[AiQuote] = []
        for q in rows:
            msg_id = self._src.evidence.get(q.id.strip().strip("[]"), "")
            # The mark of a reply was added by this program; nobody said it.
            text = _REPLY_RE.sub("", self._src.pseudo.inbound(q.text.strip()))
            if not self._src.says(msg_id, text) or any(o.text == text for o in out):
                continue
            if "[已脱敏" in text:
                continue  # nothing to look at
            _body, author, when = self._src.messages[msg_id]
            out.append(AiQuote(msg_id=msg_id, text=text, member_key=author, time_label=when))
        return tuple(out[:most])

    def note(self, raw: str, kind: AiKind) -> AiNoteVersion:
        out = parse_json(raw, NoteOut)
        version = AiNoteVersion(
            title=self._text(out.title, "title", MAX_TITLE),
            text=self._text(out.text, "text", MAX_TEXT),
            quip=self._text(out.quip, "quip", MAX_QUIP),
            quotes=self._quotes(out.quotes, 4),
            score=(
                max(1, min(5, round(out.score if out.score is not None else 3)))
                if kind == AiKind.MOMENT
                else None
            ),
        )
        for name, value in (("title", version.title), ("text", version.text)):
            if not value:
                self._note(f"{name} 是空的")
        self._settle()
        return version

    def mbti(self, raw: str) -> AiNoteVersion:
        """Four letters in their fixed order, each with a reason."""
        out = parse_json(raw, _Mbti)
        axes: list[dict[str, str]] = []
        for pair in MBTI_AXES:
            row = next((a for a in out.axes if a.letter.strip().upper() in pair), None)
            if row is None or not row.text.strip():
                self._note(f"axes 里缺少 {' 或 '.join(pair)}，或者没有写理由")
                continue
            letter = row.letter.strip().upper()
            text = self._text(row.text, f"axes.{letter}", MAX_QUIP)
            axes.append({"letter": letter, "name": MBTI_NAMES[letter], "text": text})
        version = AiNoteVersion(
            title="".join(a["letter"] for a in axes),
            text=self._text(out.text, "text", MAX_TEXT),
            quip=self._text(out.quip, "quip", MAX_QUIP),
            data={"axes": axes},
        )
        if not version.text:
            self._note("text 是空的")
        self._settle()
        return version

    def terms(self, raw: str, terms: Mapping[str, str]) -> dict[str, AiNoteVersion]:
        """`{term: version}`. One bad sentence costs that sentence, not the whole answer."""
        found: dict[str, AiNoteVersion] = {}
        for row in parse_json(raw, _Terms).terms:
            term = terms.get(row.id.strip())
            if term is None:
                continue
            said = []
            for raw_text in (row.text, row.quip):
                text = self._text(raw_text, term, MAX_QUIP) if row.keep else ""
                if self._problems:
                    text, self._problems = "", []
                said.append(text)
            found[term] = AiNoteVersion(text=said[0], quip=said[1], keep=row.keep)
        if len(found) * 2 < len(terms):
            raise UnusableAnswerError(["漏掉了一多半的词，每个 id 都要给出结果"])
        return found

    def report(
        self,
        raw: str,
        *,
        blocks: Mapping[str, tuple[Mapping[str, str], int]],
        chapters: Sequence[str],
        people: Mapping[str, str],
        real_texts: Callable[[], Sequence[str]],
    ) -> dict[str, Any]:
        """Picks as candidate keys, chapter openers, closing words, awards, and the scene.

        `blocks` maps a block to its candidates and the most it can show; `people` maps the codes
        that may get an award to their members.
        """
        out = parse_json(raw, _Report)
        picks = _chosen(out.picks, blocks)
        quips = self._openers(out.quips, chapters)
        epilogue = self._text(out.epilogue, "epilogue", 200)
        if not picks and not quips:
            self._note("picks 和 quips 都是空的")
        awards: list[dict[str, str]] = []
        for a in out.awards:
            owner = people.get(a.member.strip())
            if owner is None or any(x["member_key"] == owner for x in awards):
                continue
            title = self._text(a.title, "awards.title", MAX_TITLE)
            awards.append(
                {
                    "member_key": owner,
                    "title": title,
                    "text": self._text(a.text, "awards.text", 160),
                }
            )
        theatre = None
        if out.theatre is not None and out.theatre.lines:
            theatre = self._scene(out.theatre, real_texts())
        self._settle()
        return {
            "picks": picks,
            "quips": quips,
            "epilogue": epilogue,
            "awards": awards[:6],
            "theatre": theatre,
        }

    def page(
        self,
        raw: str,
        *,
        blocks: Mapping[str, tuple[Mapping[str, str], int]],
        chapters: Sequence[str],
        words: str,
    ) -> dict[str, Any]:
        """One member's page. `words` is the block whose candidates may get a comment."""
        out = parse_json(raw, _Page)
        picks = _chosen(out.picks, blocks)
        quips = self._openers(out.quips, chapters)
        epilogue = self._text(out.epilogue, "epilogue", 200)
        if not picks and not quips:
            self._note("picks 和 quips 都是空的")
        self._settle()
        remarks: dict[str, str] = {}
        for key, term in blocks.get(words, ({}, 0))[0].items():
            text = self._text(out.remarks.get(key, ""), term, MAX_QUIP)
            if self._problems:  # costs this comment, not the page
                self._problems = []
            elif text:
                remarks[term] = text
        return {"picks": picks, "quips": quips, "remarks": remarks, "epilogue": epilogue}

    def _openers(self, quips: Mapping[str, str], chapters: Sequence[str]) -> dict[str, str]:
        return {
            c: self._text(quips[c], f"quips.{c}", MAX_QUIP)
            for c in chapters
            if quips.get(c, "").strip()
        }

    def _scene(self, t: _Theatre, real_texts: Sequence[str]) -> dict[str, Any]:
        scene = {
            "title": self._text(t.title, "theatre.title", MAX_TITLE),
            "text": self._text(t.setting, "theatre.setting", 200),
            "lines": [
                {
                    "speaker": self._text(x.speaker, "theatre.speaker", 20),
                    "text": self._text(x.text, "theatre.lines", 200),
                }
                for x in t.lines[:14]
                if x.text.strip()
            ],
        }
        spoken = "".join(str(x["text"]) for x in scene["lines"])  # type: ignore[index]
        copied = copied_words(spoken, real_texts)
        if copied:
            self._note(f"台词“{copied}”和真实发言一样，换成新编的")
        return scene


def _chosen(
    wanted: Mapping[str, Sequence[str]], blocks: Mapping[str, tuple[Mapping[str, str], int]]
) -> dict[str, list[str]]:
    """Candidate keys of every known block, in the order of the model, up to what fits."""
    picks: dict[str, list[str]] = {}
    for block, ids in wanted.items():
        if block not in blocks:
            continue
        candidates, most = blocks[block]
        keys = [candidates[i] for i in dict.fromkeys(ids) if i in candidates]
        if keys:
            picks[block] = keys[:most]
    return picks


def _shingles(text: str) -> set[str]:
    """Letters and digits only, without counting member names."""
    norm = re.sub(r"[\W_]+", "", normalize_width(strip_placeholders(text))).casefold()
    return {norm[i : i + FICTION_OVERLAP] for i in range(len(norm) - FICTION_OVERLAP + 1)}


def copied_words(spoken: str, real_texts: Sequence[str]) -> str | None:
    """A piece of invented speech that somebody really said."""
    wanted = _shingles(spoken)
    for text in real_texts:
        hit = wanted & _shingles(text)
        if hit:
            return min(hit)
    return None


def read_images(raw: str, md5s: Sequence[str], pseudo: Pseudonymizer) -> dict[str, tuple[str, str]]:
    """Return `{md5: (caption, tag)}`; text seen inside a picture is masked like chat text."""
    by_label = {f"I{i + 1}": md5 for i, md5 in enumerate(md5s)}

    def clean(text: str, limit: int) -> str:
        # A picture is no proof of identity, so names are dropped instead of bound to a member.
        masked = MEMBER_PLACEHOLDER_RE.sub("某成员", pseudo.canonical(text))
        return " ".join(STAT_PLACEHOLDER_RE.sub("", masked).split())[:limit]

    out: dict[str, tuple[str, str]] = {}
    items = [i for i in parse_json(raw, _Images).images if i.image.strip() in by_label]
    if not items:
        raise UnusableAnswerError(["没有给出任何图片的说明"])
    for item in items:
        caption = clean(item.caption, 120)
        if caption and caption.lower() != "unknown":
            out[by_label[item.image.strip()]] = (caption, clean(item.tag, 12))
    return out
