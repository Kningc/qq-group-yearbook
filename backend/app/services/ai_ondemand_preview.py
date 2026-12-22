"""Previews for on-demand readings (event, pair, comparison) and single-section rewrites."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from app.ai.modes import mapreduce, ondemand
from app.ai.modes.common import BASE_RULES
from app.ai.packer import select_window
from app.ai.tokens import estimate_tokens
from app.domain.ai_models import (
    MIN_PERSON_MESSAGES,
    AiArtifact,
    AiMode,
    AiRun,
    AiSection,
    AiSlot,
    ConfirmMode,
    SectionKind,
)
from app.domain.ai_stats import member_stat_key
from app.domain.errors import AiBudgetError, AiSampleError, NotFoundError
from app.domain.ids import DatasetId, MemberKey
from app.services.ai_config_service import AiConfigService
from app.services.ai_material import AiMaterial, AiMaterialLoader, AiScope, alias_table
from app.services.ai_run_factory import AiRunFactory, Draft, PreviewSpec
from app.services.compare_service import CompareService
from app.services.network_service import NetworkEvolutionService

ONDEMAND_MIN_MESSAGES = 50
ONDEMAND_MAX_MESSAGES = 300


def _row(label: str, value: float | int, unit: str = "count") -> dict[str, str]:
    if unit == "ratio":
        return {"label": label, "text": f"{value * 100:.1f}%"}
    whole = float(value).is_integer()
    return {"label": label, "text": f"{value:,.0f}" if whole else f"{value:,.1f}"}


class OndemandPreviewBuilder:
    def __init__(
        self,
        *,
        config: AiConfigService,
        factory: AiRunFactory,
        material: AiMaterialLoader,
        network: NetworkEvolutionService,
        compare: CompareService,
    ) -> None:
        self._config = config
        self._factory = factory
        self._material = material
        self._network = network
        self._compare = compare

    def preview(self, dataset_id: str, spec: PreviewSpec, budget: int) -> AiRun:
        config = self._config.require_slot(AiSlot.ONDEMAND)
        fingerprint = self._material.fingerprint(dataset_id, use_captions=spec.scope.use_captions)
        target = str(spec.options.get("target") or "event")
        if target == "compare":  # the two periods are the scope; a window would cut into them
            spec = replace(spec, scope=replace(spec.scope, start_ts_ms=None, end_ts_ms=None))
        material = self._material.load(dataset_id, spec.scope)
        room = min(config.max_input_tokens, budget - config.max_output_tokens) - (
            estimate_tokens(BASE_RULES) + 900
        )
        if room < 500:
            raise AiBudgetError("预算太小，放不下一次完整的解读")
        extra = ""
        stats: dict[str, dict[str, str]]
        if target == "pair":
            label, stats, extra, windows = self._pair_target(dataset_id, spec, material)
        elif target == "compare":
            label, stats, extra, windows = self._compare_target(dataset_id, spec, material)
        else:
            target = "event"
            label, stats, windows = self._event_target(spec, material)
        costs = material.costs()
        share = len(windows)
        indexes: set[int] = set()
        for lo, hi, wanted in windows:
            picked = select_window(
                material.messages[lo:hi],
                costs[lo:hi],
                wanted,
                min_messages=ONDEMAND_MIN_MESSAGES // share,
                max_messages=ONDEMAND_MAX_MESSAGES // share,
                max_tokens=int(room * 0.93) // share,
            )
            indexes.update(lo + i for i in picked)
        chosen = sorted(indexes)
        if not chosen:
            raise AiSampleError("预算内没有可以完整放下的相关对话")
        ids = [str(material.messages[i].msg_id) for i in chosen]
        aliases = alias_table(ids)
        evidence = {alias: mid for mid, alias in aliases.items()}
        request = ondemand.build_request(
            config,
            task=target,
            label=material.pseudo.outbound(label),
            transcript=material.transcript(chosen, aliases),
            stats=stats,
            pseudo=material.pseudo,
            fingerprint=fingerprint,
            extra=material.pseudo.outbound(extra),
        )
        coverage = {
            "total_messages": len(material.messages),
            "read_messages": len(chosen),
            "coverage_ratio": round(len(chosen) / len(material.messages), 6),
        }
        return self._factory.create_run(
            dataset_id=dataset_id,
            mode=AiMode.ONDEMAND,
            label=label,
            drafts=[Draft("按需解读", request, config, coverage, evidence=evidence)],
            budget=budget,
            confirm_mode=ConfirmMode.STRICT,
            scope=spec.scope,
            options={**spec.options, "target": target},
            context={
                "codes": material.pseudo.codes,
                "stats": stats,
                "coverage": coverage,
            },
            fingerprint=fingerprint,
        )

    @staticmethod
    def _event_target(
        spec: PreviewSpec, material: AiMaterial
    ) -> tuple[str, dict[str, dict[str, str]], list[tuple[int, int, dict[str, float]]]]:
        event_id = str(spec.options.get("event_id") or "")
        event = next((e for e in material.events if e.event_id == event_id), None)
        if event is None:
            raise NotFoundError(f"Event not found in current scope: {event_id}")
        core = set(event.core_msg_ids)
        wanted = {mid: 3.0 if mid in core else 1.0 for mid in event.all_msg_ids}
        stats = {
            "event.messages": _row("事件消息条数", event.message_count),
            "event.speakers": _row("参与人数", event.unique_speakers),
            "event.threads": _row("并行话题数", event.parallel_thread_count),
        }
        label = f"事件 · {material.pseudo.canonical(event.title)}"
        return label, stats, [(0, len(material.messages), wanted)]

    def _pair_target(
        self, dataset_id: str, spec: PreviewSpec, material: AiMaterial
    ) -> tuple[str, dict[str, dict[str, str]], str, list[tuple[int, int, dict[str, float]]]]:
        a, b = str(spec.options.get("member_a") or ""), str(spec.options.get("member_b") or "")
        counts = self._material.person_counts(dataset_id, spec.scope)
        low = [mk for mk in (a, b) if counts.get(mk, 0) < MIN_PERSON_MESSAGES]
        if low or a == b:
            raise AiSampleError(
                f"两位成员的有效发言都要达到 {MIN_PERSON_MESSAGES} 条，才能生成搭档解读"
            )
        pair = self._network.get_pair_comparison(
            DatasetId(dataset_id),
            MemberKey(a),
            MemberKey(b),
            interaction_scope=spec.scope.interaction_scope,
            start_ts_ms=spec.scope.start_ts_ms,
            end_ts_ms=spec.scope.end_ts_ms,
            timezone=spec.scope.timezone,
        ).stats
        wanted = {str(mid): 1.0 for mid in pair["interaction_msg_ids"]}
        if not wanted:
            raise AiSampleError("两位成员在当前范围内没有明确互动")
        token_a, token_b = f"{{{{member:{a}}}}}", f"{{{{member:{b}}}}}"
        stats = {
            "pair.total": _row("双方明确互动次数", pair["total_interactions"]),
            "pair.a_to_b": _row("甲对乙互动次数", pair["a_to_b"]["total"]),
            "pair.b_to_a": _row("乙对甲互动次数", pair["b_to_a"]["total"]),
        }
        label = f"搭档 · {token_a} 与 {token_b}"
        extra = f"甲是 {token_a}，乙是 {token_b}。"
        return label, stats, extra, [(0, len(material.messages), wanted)]

    def _compare_target(
        self, dataset_id: str, spec: PreviewSpec, material: AiMaterial
    ) -> tuple[str, dict[str, dict[str, str]], str, list[tuple[int, int, dict[str, float]]]]:
        o = spec.options
        custom = None
        if o.get("period_a") and o.get("period_b"):
            a0, a1 = (date.fromisoformat(str(x)) for x in o["period_a"])
            b0, b1 = (date.fromisoformat(str(x)) for x in o["period_b"])
            custom = ((a0, a1), (b0, b1))
        result = self._compare.compare_periods(
            DatasetId(dataset_id),
            preset=str(o.get("preset") or "halves"),
            anchor=o.get("anchor"),
            custom=custom,
            interaction_scope=spec.scope.interaction_scope,
            timezone=spec.scope.timezone,
        )
        stats: dict[str, dict[str, str]] = {}
        for metric in result.metrics:
            for side, name, value in (
                ("a", "基期", metric.value_a),
                ("b", "对比期", metric.value_b),
            ):
                if value is not None:
                    stats[f"{side}.{metric.key}"] = _row(
                        f"{name}{metric.label}", value, metric.unit
                    )
        topics = result.explanation.topics
        rising = [t.term for t in (topics.rising if topics else ())][:6]
        cooling = [t.term for t in (topics.cooling if topics else ())][:6]
        windows: list[tuple[int, int, dict[str, float]]] = []
        for side_terms, period in ((cooling, result.period_a), (rising, result.period_b)):
            idx = [
                i
                for i, m in enumerate(material.messages)
                if period.start_ts_ms <= m.ts_ms <= period.end_ts_ms
            ]
            if not idx:
                raise AiSampleError(f"{period.label}没有有效发言，无法对照解读")
            wanted = {
                str(material.messages[i].msg_id): 1.0
                + 4.0 * sum(t in material.messages[i].clean_text for t in side_terms)
                for i in idx
            }
            windows.append((idx[0], idx[-1] + 1, wanted))
        clean = material.pseudo.canonical
        extra = (
            f"基期 {result.period_a.start_date} 至 {result.period_a.end_date}；"
            f"对比期 {result.period_b.start_date} 至 {result.period_b.end_date}。\n"
            f"降温的词：{'、'.join(clean(t) for t in cooling) or '无'}；"
            f"升温的词：{'、'.join(clean(t) for t in rising) or '无'}"
        )
        label = (
            f"对比 · {result.period_a.start_date}～{result.period_a.end_date} 与 "
            f"{result.period_b.start_date}～{result.period_b.end_date}"
        )
        return label, stats, extra, windows

    # ---- rewriting one section -----------------------------------------------------------

    def preview_regenerate(self, artifact: AiArtifact, section: AiSection) -> AiRun:
        """Rewrite one section from its own evidence; every other section stays untouched."""
        budget = self._factory.budget(None)
        config = self._config.require_slot(AiSlot.ONDEMAND)
        fingerprint = self._material.fingerprint(artifact.dataset_id, use_captions=False)
        scope = AiScope.from_record(artifact.scope)
        material = self._material.load(artifact.dataset_id, scope)
        aliases: dict[str, str] = {}
        options = dict(artifact.scope.get("options") or {})
        if section.kind == SectionKind.THEATRE:
            speakers = sorted(
                material.pseudo.codes[mk] for mk in {str(m.member_key) for m in material.messages}
            )
            request = mapreduce.build_theatre_request(
                config,
                codes=speakers,
                options=options,
                pseudo=material.pseudo,
                fingerprint=fingerprint,
            )
        else:
            allowed = set(artifact.authorized_msg_ids)
            index = [i for i, m in enumerate(material.messages) if str(m.msg_id) in allowed]
            costs = material.costs()
            room = int((config.max_input_tokens - estimate_tokens(BASE_RULES) - 900) * 0.93)
            picked = select_window(
                [material.messages[i] for i in index],
                [costs[i] for i in index],
                {mid: 1.0 for mid in section.evidence_ids},
                min_messages=ONDEMAND_MIN_MESSAGES,
                max_messages=ONDEMAND_MAX_MESSAGES,
                max_tokens=room,
            )
            chosen = [index[i] for i in picked]
            if allowed and not chosen:
                raise AiSampleError("这一段没有可用的证据原文，无法重新生成，请手动编辑")
            aliases = alias_table([str(material.messages[i].msg_id) for i in chosen])
            subject = section.subject_member_key
            rows = {
                k: v
                for k, v in artifact.stats.items()
                if not subject or k.startswith(member_stat_key(subject, ""))
            }
            original = material.pseudo.scrub(section.text)
            material.pseudo.assert_safe(original)
            request = ondemand.build_request(
                config,
                task="section",
                label=material.pseudo.outbound(material.pseudo.scrub(section.title or "短评")),
                transcript=material.transcript(chosen, aliases) or "（这一段只依据统计）",
                stats=rows if section.kind != SectionKind.AWARD else {},
                pseudo=material.pseudo,
                fingerprint=fingerprint,
                extra="原文案：" + material.pseudo.outbound(original),
            )
        evidence = {alias: mid for mid, alias in aliases.items()}
        return self._factory.create_run(
            dataset_id=artifact.dataset_id,
            mode=AiMode.REGENERATE,
            label=f"重写 · {section.title or '短评'}",
            drafts=[Draft("单段重写", request, config, evidence=evidence)],
            budget=budget,
            confirm_mode=ConfirmMode.STRICT,
            scope=scope,
            options={
                "lineage_id": artifact.lineage_id,
                "section": section.model_dump(mode="json"),
            },
            context={
                "codes": material.pseudo.codes,
                "stats": artifact.stats,
                "coverage": artifact.coverage,
            },
            fingerprint=fingerprint,
        )
