"""The one way chat is written into a request, and read back to check the answer against it."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from app.ai.answers import Source
from app.ai.pseudonymizer import Pseudonymizer
from app.domain.ai_models import AiRequest

GAP = "……"
_LINE_RE = re.compile(r"\[(m\d{4}) (\d\d:\d\d)\] (P\d{2,4}|未知成员)：(.*)")
_DAY_RE = re.compile(r"— (\d{4}-\d\d-\d\d) —")


def write(
    indexes: Sequence[int],
    row: Callable[[int], tuple[int, str, str, str]],
    tz: ZoneInfo,
) -> str:
    """Render messages with day headings and a mark wherever something was left out.

    `row` gives `(ts_ms, alias, code, outbound text)` of one message; text never holds line breaks.
    """
    out: list[str] = []
    day = ""
    last: int | None = None
    for i in indexes:
        ts_ms, alias, who, text = row(i)
        when = datetime.fromtimestamp(ts_ms / 1000, tz=tz)
        if (today := f"— {when:%Y-%m-%d} —") != day:
            out.append(today)
            day = today
        elif last is not None and i != last + 1:
            out.append(GAP)
        out.append(f"[{alias} {when:%H:%M}] {who}：{text}")
        last = i
    return "\n".join(out)


def read_back(request: AiRequest, pseudo: Pseudonymizer) -> Source:
    """What exactly this request showed the model."""
    owners = {code: key for key, code in pseudo.codes.items()}
    messages: dict[str, tuple[str, str, str]] = {}
    facts: list[str] = []
    day = ""
    user = request.body["messages"][1]["content"]
    for line in user.split("\n") if isinstance(user, str) else ():
        heading = _DAY_RE.fullmatch(line)
        match = _LINE_RE.fullmatch(line)
        if heading:
            day = heading.group(1)
            facts.append(day.replace("-", " "))
        elif match and match.group(1) in request.evidence:
            alias, clock, code, text = match.groups()
            messages[request.evidence[alias]] = (
                pseudo.inbound(text),
                owners.get(code, ""),
                f"{day} {clock}",
            )
        else:
            facts.append(line)
    return Source(
        pseudo=pseudo, messages=messages, evidence=request.evidence, facts="\n".join(facts)
    )
