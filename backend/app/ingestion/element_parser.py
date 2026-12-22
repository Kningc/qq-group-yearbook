"""Exact QCE 15-element parser, text/markdown priority cleaner, and privacy boundary.

Privacy boundary:
- Strips `sender.remark`, `sender.name`, `reply.data.senderName`, `at.data.name`,
  `mentions[].name`, `forward` inner sender names, and raw `system` text at entry.
"""

from __future__ import annotations

import hashlib
from typing import Any

import orjson

from app.domain.entities import (
    CanonicalMessage,
    LocalAssetCandidate,
    MessageElement,
    ParsedRecord,
)
from app.domain.enums import ElementType
from app.domain.ids import GroupId, MemberKey, MsgId, VariantHash, make_member_key
from app.ingestion.text_sanitizer import (
    clean_markdown_text,
    clean_plain_text,
    extract_emojis,
    extract_structured_at_names,
    extract_urls,
    strip_at_labels_across_text_runs,
    strip_duplicate_at_labels,
)

_KNOWN_ELEMENT_TYPES: dict[str, ElementType] = {e.value: e for e in ElementType}


def _opt_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _opt_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _is_at_all(at_type: int | None, uid: str | None) -> bool:
    if at_type == 1:
        return True
    return (uid or "").strip().lower() in {"all", "0"}


def _safe_file_ext(filename: str | None) -> str | None:
    if not filename or "." not in filename:
        return None
    ext = filename.rsplit(".", 1)[-1].strip().lower()
    if not ext or len(ext) > 16 or "/" in ext or "\\" in ext:
        return None
    return ext


def _compute_variant_hash(canonical_dict: dict[str, Any]) -> VariantHash:
    raw = orjson.dumps(canonical_dict, option=orjson.OPT_SORT_KEYS)
    return VariantHash(hashlib.sha256(raw).hexdigest())


def parse_raw_message(
    raw: dict[str, Any],
    group_id: GroupId,
    *,
    chunk_index: int = 0,
    line_no: int = 0,
    source_order: int = 0,
) -> ParsedRecord:
    """Parse one raw QCE message JSON object into a privacy-safe ParsedRecord."""
    msg_id_str = _opt_str(raw.get("id"))
    if not msg_id_str:
        raise ValueError("Missing required message 'id'")

    ts_ms = _opt_int(raw.get("timestamp"))
    if ts_ms is None:
        raise ValueError("Missing or non-integer message 'timestamp'")

    seq_raw = str(raw.get("seq", "")).strip()
    seq_num = _opt_int(seq_raw) if seq_raw else None
    raw_type = str(raw.get("type", "unknown"))

    # Sender: strictly ignore `remark` and `name`!
    sender = _as_dict(raw.get("sender"))
    sender_uid = _opt_str(sender.get("uid"))
    sender_uin = _opt_str(sender.get("uin"))
    sender_group_card = _opt_str(sender.get("groupCard"))
    sender_nickname = _opt_str(sender.get("nickname"))
    sender_title = _opt_str(sender.get("title"))
    member_key = make_member_key(sender_uid, sender_uin)

    is_system = bool(raw.get("system", False))
    is_recalled = bool(raw.get("recalled", False))
    is_valid = not (is_system or is_recalled)

    content = _as_dict(raw.get("content"))
    raw_elements = _as_list(content.get("elements"))
    raw_mentions = _as_list(content.get("mentions"))

    structured_at_names = extract_structured_at_names(raw_elements, raw_mentions)

    parsed_elements: list[MessageElement] = []
    text_parts: list[str] = []
    markdown_parts: list[str] = []
    asset_candidates: list[LocalAssetCandidate] = []
    bot_signals: set[str] = set()
    at_keys: list[MemberKey] = []
    has_at_all = False
    reply_to_msg_id: MsgId | None = None

    for idx, item in enumerate(raw_elements):
        if not isinstance(item, dict):
            continue
        et_raw = str(item.get("type", "unknown"))
        elem_type = _KNOWN_ELEMENT_TYPES.get(et_raw, ElementType.UNKNOWN)
        data = _as_dict(item.get("data"))

        # Privacy boundary: system/recalled messages may embed friend remarks inside raw
        # text/markdown/system elements; strip all free-form text and reconstruct structurally.
        if not is_valid:
            if elem_type == ElementType.SYSTEM:
                parsed_elements.append(
                    MessageElement(
                        elem_index=idx,
                        elem_type=ElementType.SYSTEM,
                        system_sub_type=_opt_str(data.get("subType")),
                    )
                )
            elif elem_type in (ElementType.TEXT, ElementType.MARKDOWN):
                parsed_elements.append(
                    MessageElement(
                        elem_index=idx,
                        elem_type=ElementType.SYSTEM,
                        system_sub_type="recall" if is_recalled else "system_text",
                    )
                )
            continue

        if elem_type == ElementType.TEXT:
            t_raw = data.get("text")
            t_str = str(t_raw) if isinstance(t_raw, str) else ""
            if t_str:
                text_parts.append(t_str)
            parsed_elements.append(
                MessageElement(elem_index=idx, elem_type=elem_type, text=clean_plain_text(t_str))
            )

        elif elem_type == ElementType.MARKDOWN:
            md_raw = data.get("content")
            if not isinstance(md_raw, str) or not md_raw.strip():
                md_raw = data.get("summary")
            md_str = str(md_raw) if isinstance(md_raw, str) else ""
            if structured_at_names and md_str:
                md_str = strip_duplicate_at_labels(md_str, structured_at_names)
            md_clean = clean_markdown_text(md_str)
            if structured_at_names and md_clean:
                md_names = sorted(
                    {
                        n
                        for raw_n in structured_at_names
                        for n in (raw_n, clean_markdown_text(raw_n))
                        if n
                    },
                    key=len,
                    reverse=True,
                )
                md_clean = clean_plain_text(strip_duplicate_at_labels(md_clean, md_names))
            if md_clean:
                markdown_parts.append(md_clean)
            bot_signals.add("markdown_element")
            parsed_elements.append(
                MessageElement(elem_index=idx, elem_type=elem_type, text=md_clean)
            )

        elif elem_type == ElementType.IMAGE:
            md5 = _opt_str(data.get("md5"))
            md5_norm = md5.lower() if md5 else None
            sub_type = _opt_str(data.get("subType")) or "unknown"
            size = _opt_int(data.get("size"))
            width = _opt_int(data.get("width"))
            height = _opt_int(data.get("height"))
            local_path = _opt_str(data.get("localPath"))
            if md5_norm and local_path:
                asset_candidates.append(
                    LocalAssetCandidate(
                        md5=md5_norm,
                        asset_type="image",
                        sub_type=sub_type,
                        relative_path=local_path,
                        declared_size=size,
                        width=width,
                        height=height,
                    )
                )
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    md5=md5_norm,
                    sub_type=sub_type,
                    size=size,
                    width=width,
                    height=height,
                    url=_opt_str(data.get("url")),
                )
            )

        elif elem_type == ElementType.FACE:
            extra: dict[str, Any] = {
                k: data[k]
                for k in (
                    "faceType",
                    "randomType",
                    "resultId",
                    "chainCount",
                    "packId",
                    "stickerId",
                    "stickerType",
                    "sourceType",
                )
                if data.get(k) is not None
            }
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    face_id=_opt_str(data.get("id")),
                    extra_json=extra,
                )
            )

        elif elem_type == ElementType.MARKET_FACE:
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    emoji_id=_opt_str(data.get("emojiId")),
                    emoji_package_id=_opt_str(data.get("emojiPackageId")),
                    tab_name=_opt_str(data.get("tabName")),
                    url=_opt_str(data.get("url")) or _opt_str(data.get("fallbackUrl")),
                )
            )

        elif elem_type == ElementType.REPLY:
            ref_id_str = _opt_str(data.get("referencedMessageId")) or _opt_str(
                data.get("messageId")
            )
            ref_msg_id = MsgId(ref_id_str) if ref_id_str else None
            if reply_to_msg_id is None and ref_msg_id is not None:
                reply_to_msg_id = ref_msg_id
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    referenced_msg_id=ref_msg_id,
                    target_uin=_opt_str(data.get("senderUin")),
                )
            )

        elif elem_type == ElementType.AT:
            at_type = _opt_int(data.get("atType"))
            t_uid = _opt_str(data.get("uid"))
            t_uin = _opt_str(data.get("uin"))
            if _is_at_all(at_type, t_uid):
                has_at_all = True
            elif t_uid or t_uin:
                mk = make_member_key(t_uid, t_uin)
                if mk not in at_keys:
                    at_keys.append(mk)
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    at_type=at_type,
                    target_uid=t_uid,
                    target_uin=t_uin,
                )
            )

        elif elem_type == ElementType.JSON:
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    app_name=_opt_str(data.get("appName")),
                    url=_opt_str(data.get("url")),
                    extra_json={
                        k: str(data[k])
                        for k in ("title", "description")
                        if isinstance(data.get(k), str) and data[k].strip()
                    },
                )
            )

        elif elem_type in (ElementType.VIDEO, ElementType.AUDIO):
            size = _opt_int(data.get("size"))
            duration = _opt_int(data.get("duration"))
            local_path = _opt_str(data.get("localPath"))
            md5 = _opt_str(data.get("md5"))
            if md5 and local_path:
                asset_candidates.append(
                    LocalAssetCandidate(
                        md5=md5.lower(),
                        asset_type=elem_type.value,
                        relative_path=local_path,
                        declared_size=size,
                    )
                )
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    size=size,
                    duration=duration,
                    url=_opt_str(data.get("url")),
                )
            )

        elif elem_type == ElementType.FILE:
            ext = _safe_file_ext(_opt_str(data.get("filename")))
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    md5=_opt_str(data.get("md5")),
                    size=_opt_int(data.get("size")),
                    extra_json={"ext": ext} if ext else {},
                )
            )

        elif elem_type == ElementType.FORWARD:
            msg_count = _opt_int(data.get("messageCount"))
            if msg_count is None and isinstance(data.get("messages"), list):
                msg_count = len(data["messages"])
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    forward_message_count=msg_count or 0,
                )
            )

        elif elem_type == ElementType.INLINE_KEYBOARD:
            bot_appid = _opt_str(data.get("botAppid"))
            bot_signals.add(
                f"inline_keyboard:botAppid:{bot_appid}" if bot_appid else "inline_keyboard"
            )
            rows = data.get("rows")
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    bot_appid=bot_appid,
                    extra_json={"row_count": len(rows)} if isinstance(rows, list) else {},
                )
            )

        elif elem_type == ElementType.WALLET:
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    extra_json={"has_payload": bool(data.get("payload"))},
                )
            )

        elif elem_type == ElementType.SYSTEM:
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=elem_type,
                    system_sub_type=_opt_str(data.get("subType")),
                )
            )

        else:
            parsed_elements.append(
                MessageElement(
                    elem_index=idx,
                    elem_type=ElementType.UNKNOWN,
                    extra_json={"raw_elem_type": et_raw},
                )
            )

    # Reconcile `content.mentions` with `at` elements without double-counting, ignoring `name`.
    for mention in raw_mentions:
        if not isinstance(mention, dict):
            continue
        m_type = _opt_str(mention.get("type"))
        m_uid = _opt_str(mention.get("uid"))
        if m_type == "all" or _is_at_all(None, m_uid):
            has_at_all = True
        elif m_uid:
            mk = make_member_key(m_uid, None)
            if mk not in at_keys:
                at_keys.append(mk)

    if is_valid and structured_at_names:
        text_parts = strip_at_labels_across_text_runs(
            parsed_elements, raw_elements, structured_at_names
        )

    # Deterministic text/markdown priority cleaning (no double counting).
    text_joined = clean_plain_text("".join(text_parts))
    md_joined = clean_plain_text("\n".join(markdown_parts))
    has_text_elem = bool(text_joined) if is_valid else False
    has_markdown_elem = bool(md_joined) if is_valid else False
    clean_text = text_joined if has_text_elem else (md_joined if has_markdown_elem else "")

    has_analyzable_text = bool(clean_text) if is_valid else False
    urls = extract_urls(clean_text) if is_valid else ()
    emojis = extract_emojis(clean_text) if is_valid else ()

    # Content-addressed variant_hash (independent of DB-assigned group_id or container layout).
    canonical_basis: dict[str, Any] = {
        "msg_id": msg_id_str,
        "seq_raw": seq_raw,
        "ts_ms": ts_ms,
        "member_key": str(member_key),
        "raw_type": raw_type,
        "is_system": is_system,
        "is_recalled": is_recalled,
        "is_valid": is_valid,
        "has_text_elem": has_text_elem,
        "has_markdown_elem": has_markdown_elem,
        "has_analyzable_text": has_analyzable_text,
        "clean_text": clean_text if is_valid else "",
        "reply_to_msg_id": str(reply_to_msg_id) if reply_to_msg_id else None,
        "at_member_keys": [str(k) for k in at_keys],
        "has_at_all": has_at_all,
        "elements": [e.model_dump(mode="json") for e in parsed_elements],
    }
    variant_hash = _compute_variant_hash(canonical_basis)

    message = CanonicalMessage(
        group_id=group_id,
        msg_id=MsgId(msg_id_str),
        variant_hash=variant_hash,
        seq_raw=seq_raw,
        seq_num=seq_num,
        ts_ms=ts_ms,
        member_key=member_key,
        raw_type=raw_type,
        is_system=is_system,
        is_recalled=is_recalled,
        is_valid=is_valid,
        has_text_elem=has_text_elem,
        has_markdown_elem=has_markdown_elem,
        has_analyzable_text=has_analyzable_text,
        clean_text=clean_text if is_valid else "",
        char_count=len(clean_text) if is_valid else 0,
        reply_to_msg_id=reply_to_msg_id,
        elements=tuple(parsed_elements),
        at_member_keys=tuple(at_keys),
        has_at_all=has_at_all,
        urls=urls,
        emojis=emojis,
    )

    return ParsedRecord(
        message=message,
        sender_uid=sender_uid,
        sender_uin=sender_uin,
        sender_group_card=sender_group_card,
        sender_nickname=sender_nickname,
        sender_title=sender_title,
        bot_signals=tuple(sorted(bot_signals)),
        asset_candidates=tuple(asset_candidates),
        chunk_index=chunk_index,
        line_no=line_no,
        source_order=source_order,
    )
