"""SQL CTE and structured filter clause builders for variant-aware three-tier search."""

from __future__ import annotations

from app.domain.entities import Dataset
from app.domain.enums import InteractionScope
from app.domain.ids import MemberKey
from app.nlp.tokenizer import PlannedTerm, TermRoute
from app.storage.repos.reconcile import PRIORITY_ORDER_SQL


def build_selected_cte(
    dataset: Dataset,
    *,
    include_payload: bool = False,
) -> tuple[str, list[object]]:
    """Build dataset-scoped `selected_msgs` CTE matching SqliteDatasetView semantics."""
    payload_col = ",\n                    mv.normalized_payload_zstd" if include_payload else ""
    if len(dataset.import_ids) == 1:
        cte = f"""
            selected_msgs AS (
                SELECT
                    ms.group_id,
                    ms.msg_id,
                    ms.variant_hash,
                    ms.source_order,
                    mv.member_key,
                    mv.ts_ms,
                    mv.seq_num,
                    mv.is_valid,
                    mv.has_analyzable_text,
                    mv.reply_to_msg_id{payload_col}
                FROM message_sources ms
                JOIN imports i ON i.import_id = ms.import_id
                JOIN message_variants mv
                  ON mv.group_id = ms.group_id
                 AND mv.msg_id = ms.msg_id
                 AND mv.variant_hash = ms.variant_hash
                WHERE ms.group_id = ?
                  AND ms.import_id = ?
                  AND i.status = 'committed'
            )
        """
        return cte, [dataset.group_id, dataset.import_ids[0]]

    placeholders = ",".join("?" for _ in dataset.import_ids)
    cte = f"""
        ranked_sources AS (
            SELECT
                ms.group_id,
                ms.msg_id,
                ms.variant_hash,
                ms.source_order,
                ROW_NUMBER() OVER (
                    PARTITION BY ms.group_id, ms.msg_id
                    ORDER BY {PRIORITY_ORDER_SQL}
                ) AS rn
            FROM message_sources ms
            JOIN imports i ON i.import_id = ms.import_id
            WHERE ms.group_id = ?
              AND ms.import_id IN ({placeholders})
              AND i.status = 'committed'
        ),
        selected_msgs AS (
            SELECT
                r.group_id,
                r.msg_id,
                r.variant_hash,
                r.source_order,
                mv.member_key,
                mv.ts_ms,
                mv.seq_num,
                mv.is_valid,
                mv.has_analyzable_text,
                mv.reply_to_msg_id{payload_col}
            FROM ranked_sources r
            JOIN message_variants mv
              ON mv.group_id = r.group_id
             AND mv.msg_id = r.msg_id
             AND mv.variant_hash = r.variant_hash
            WHERE r.rn = 1
        )
    """
    return cte, [dataset.group_id, *dataset.import_ids]


def build_dataset_edges_cte(dataset: Dataset) -> tuple[str, list[object]]:
    """Build strictly dataset-scoped interaction edges CTE (zero cross-import leakage)."""
    imp_placeholders = ",".join("?" for _ in dataset.import_ids)
    cte = f"""
        dataset_uin_map AS (
            SELECT uin, member_key
            FROM (
                SELECT
                    p.uin,
                    p.member_key,
                    ROW_NUMBER() OVER (
                        PARTITION BY p.uin
                        ORDER BY {PRIORITY_ORDER_SQL}
                    ) AS rn
                FROM member_import_profiles p
                JOIN imports i ON i.import_id = p.import_id
                WHERE p.group_id = ?
                  AND p.import_id IN ({imp_placeholders})
                  AND i.status = 'committed'
                  AND p.uin IS NOT NULL
            )
            WHERE rn = 1
        ),
        dataset_at_edges AS (
            SELECT
                sm.msg_id,
                sm.member_key AS from_member,
                COALESCE(m_uin.member_key, at_t.target_member_key) AS to_member
            FROM selected_msgs sm
            JOIN message_at_targets at_t
              ON at_t.group_id = sm.group_id
             AND at_t.msg_id = sm.msg_id
             AND at_t.variant_hash = sm.variant_hash
            LEFT JOIN dataset_uin_map m_uin
              ON at_t.target_member_key LIKE 'uin:%'
             AND m_uin.uin = SUBSTR(at_t.target_member_key, 5)
            WHERE sm.is_valid = 1
        ),
        dataset_reply_edges AS (
            SELECT
                sm.msg_id,
                sm.member_key AS from_member,
                ref_m.member_key AS to_member
            FROM selected_msgs sm
            JOIN selected_msgs ref_m
              ON ref_m.msg_id = sm.reply_to_msg_id
            WHERE sm.is_valid = 1
              AND sm.reply_to_msg_id IS NOT NULL
        ),
        dataset_edges AS MATERIALIZED (
            SELECT DISTINCT msg_id, from_member, to_member
            FROM (
                SELECT * FROM dataset_at_edges
                UNION ALL
                SELECT * FROM dataset_reply_edges
            )
            WHERE to_member != from_member
              AND to_member != 'unknown:anonymous'
        )
    """
    return cte, [dataset.group_id, *dataset.import_ids]


def build_matched_docs_cte(
    group_id: str,
    planned: list[PlannedTerm],
) -> tuple[str, list[object]]:
    """Build a materialized `matched_docs(group_id, msg_id, variant_hash)` CTE using FTS indexes."""
    fts_selects: list[str] = []
    fts_params: list[object] = []
    l3_checks: list[str] = []
    l3_params: list[object] = []

    for term in planned:
        if term.route == TermRoute.L1_TOKENS and term.fts_expr:
            fts_selects.append(
                "SELECT rowid AS doc_id FROM messages_fts_tokens WHERE messages_fts_tokens MATCH ?"
            )
            fts_params.append(term.fts_expr)
        elif term.route == TermRoute.L2_TRIGRAM and term.fts_expr:
            fts_selects.append(
                "SELECT rowid AS doc_id FROM messages_fts_trigram "
                "WHERE messages_fts_trigram MATCH ?"
            )
            fts_params.append(term.fts_expr)
            l3_checks.append("instr(d.clean_text_norm, ?) > 0")
            l3_params.append(term.normalized)
        elif term.route == TermRoute.L1_UNION_L3 and term.fts_expr:
            fts_selects.append(
                "SELECT doc_id FROM ("
                "SELECT rowid AS doc_id FROM messages_fts_tokens "
                "WHERE messages_fts_tokens MATCH ? "
                "UNION "
                "SELECT sd.doc_id FROM search_variant_docs sd "
                "WHERE sd.group_id = ? AND instr(sd.clean_text_norm, ?) > 0"
                ")"
            )
            fts_params.extend([term.fts_expr, group_id, term.normalized])
        else:
            l3_checks.append("instr(d.clean_text_norm, ?) > 0")
            l3_params.append(term.normalized)

    if fts_selects:
        intersect_sql = " INTERSECT ".join(fts_selects)
        extra_where = (" AND " + " AND ".join(l3_checks)) if l3_checks else ""
        cte = f"""
            fts_hits AS MATERIALIZED ({intersect_sql}),
            matched_docs AS MATERIALIZED (
                SELECT d.group_id, d.msg_id, d.variant_hash
                FROM fts_hits fh
                JOIN search_variant_docs d ON d.doc_id = fh.doc_id
                WHERE d.group_id = ?{extra_where}
            )
        """
        return cte, [*fts_params, group_id, *l3_params]

    extra_where = " AND ".join(l3_checks) if l3_checks else "1 = 1"
    cte = f"""
        matched_docs AS MATERIALIZED (
            SELECT d.group_id, d.msg_id, d.variant_hash
            FROM search_variant_docs d
            WHERE d.group_id = ? AND {extra_where}
        )
    """
    return cte, [group_id, *l3_params]


def append_scope_clause(
    where_clauses: list[str],
    where_params: list[object],
    scope: InteractionScope,
    bots: set[MemberKey],
) -> bool:
    """Append interaction_scope SQL clause using dataset_edges; return False if empty."""
    if scope == InteractionScope.HUMAN_ONLY and bots:
        ph = ",".join("?" for _ in bots)
        where_clauses.append(f"s.member_key NOT IN ({ph})")
        where_params.extend(str(b) for b in sorted(bots))
        return True

    if scope == InteractionScope.BOT_HUMAN:
        if not bots:
            return False
        ph = ",".join("?" for _ in bots)
        where_clauses.append(
            f"""EXISTS (
                SELECT 1 FROM dataset_edges de
                WHERE de.msg_id = s.msg_id
                  AND (
                      (de.from_member IN ({ph}) AND de.to_member NOT IN ({ph}))
                      OR (de.from_member NOT IN ({ph}) AND de.to_member IN ({ph}))
                  )
            )"""
        )
        bot_list = [str(b) for b in sorted(bots)]
        for _ in range(4):
            where_params.extend(bot_list)
        return True

    if scope == InteractionScope.BOT_BOT:
        if not bots:
            return False
        ph = ",".join("?" for _ in bots)
        where_clauses.append(
            f"""EXISTS (
                SELECT 1 FROM dataset_edges de
                WHERE de.msg_id = s.msg_id
                  AND de.from_member IN ({ph})
                  AND de.to_member IN ({ph})
            )"""
        )
        bot_list = [str(b) for b in sorted(bots)]
        where_params.extend(bot_list)
        where_params.extend(bot_list)
        return True

    return True


def append_element_clauses(
    where_clauses: list[str],
    where_params: list[object],
    *,
    has_image: bool | None,
    has_reply: bool | None,
    has_file: bool | None,
    elem_types: tuple[str, ...],
) -> None:
    """Append structured element/reply EXISTS clauses to search WHERE conditions."""
    for flag, etype in ((has_image, "image"), (has_file, "file")):
        if flag is True:
            where_clauses.append(
                f"EXISTS (SELECT 1 FROM message_elements me "
                f"WHERE me.group_id = s.group_id AND me.msg_id = s.msg_id "
                f"AND me.variant_hash = s.variant_hash AND me.elem_type = '{etype}')"
            )
        elif flag is False:
            where_clauses.append(
                f"NOT EXISTS (SELECT 1 FROM message_elements me "
                f"WHERE me.group_id = s.group_id AND me.msg_id = s.msg_id "
                f"AND me.variant_hash = s.variant_hash AND me.elem_type = '{etype}')"
            )

    if has_reply is True:
        where_clauses.append("s.reply_to_msg_id IS NOT NULL")
    elif has_reply is False:
        where_clauses.append("s.reply_to_msg_id IS NULL")

    if elem_types:
        subclauses: list[str] = []
        for et in elem_types:
            if et in {"photo", "sticker"}:
                subclauses.append("(me.elem_type = 'image' AND me.sub_type = ?)")
                where_params.append(et)
            else:
                subclauses.append("me.elem_type = ?")
                where_params.append(et)
        where_clauses.append(
            f"EXISTS (SELECT 1 FROM message_elements me "
            f"WHERE me.group_id = s.group_id AND me.msg_id = s.msg_id "
            f"AND me.variant_hash = s.variant_hash AND ({' OR '.join(subclauses)}))"
        )
