"""Builds the exact pseudonymized requests a user reviews before anything is sent."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from app.ai.modes import mapreduce, microcopy
from app.ai.packer import (
    KIND_LABELS,
    Fragment,
    measure_coverage,
    pack_fragments,
    split_batches,
)
from app.ai.pseudonymizer import Pseudonymizer
from app.ai.tokens import estimate_tokens
from app.domain.ai_models import (
    MIN_PERSON_MESSAGES,
    AiMode,
    AiRun,
    AiSlot,
    ConfirmMode,
)
from app.domain.ai_stats import MODULE_STAT_PREFIXES, StatValue, build_stat_table
from app.domain.errors import AiBudgetError, AiSampleError, NotFoundError
from app.services.ai_config_service import AiConfigService
from app.services.ai_material import AiMaterial, AiMaterialLoader, alias_table
from app.services.ai_ondemand_preview import OndemandPreviewBuilder
from app.services.ai_run_factory import AiRunFactory, Draft, PreviewSpec, stat_rows

MIN_BATCH_INPUT = 1_500
PROMPT_RESERVE = 200
MODULE_TITLES = {
    "group-overview": "核心总览",
    "time-rhythm": "时间节奏",
    "topics-words": "话题与热词",
    "memes-repeats": "群梗与复读",
    "emotes-stickers": "表情与贴纸",
    "social-network": "互动网络",
    "events-highlights": "名场面与事件",
    "group-records": "群纪录",
    "annual-comparison": "逐月变化",
    "epilogue": "回顾结语",
}


class AiPreviewService:
    def __init__(
        self,
        *,
        config: AiConfigService,
        factory: AiRunFactory,
        material: AiMaterialLoader,
        ondemand: OndemandPreviewBuilder,
    ) -> None:
        self._config = config
        self._factory = factory
        self._material = material
        self._ondemand = ondemand

    def preview(self, dataset_id: str, spec: PreviewSpec) -> AiRun:
        budget = self._factory.budget(spec.max_budget_tokens)
        if spec.mode == AiMode.MICROCOPY:
            return self._preview_microcopy(dataset_id, spec, budget)
        if spec.mode == AiMode.MAPREDUCE:
            return self._preview_mapreduce(dataset_id, spec, budget)
        if spec.mode == AiMode.ONDEMAND:
            return self._ondemand.preview(dataset_id, spec, budget)
        raise NotFoundError(f"Unsupported AI mode: {spec.mode}")

    # ---- mode 1 --------------------------------------------------------------------------

    def _preview_microcopy(self, dataset_id: str, spec: PreviewSpec, budget: int) -> AiRun:
        config = self._config.require_slot(AiSlot.MICROCOPY)
        fingerprint = self._material.fingerprint(dataset_id, use_captions=False)
        metrics = self._material.metrics(dataset_id, spec.scope)
        table = build_stat_table(metrics)
        members = self._material.members(dataset_id)
        pseudo = Pseudonymizer(members)
        theme = str(spec.options.get("theme_id") or "editorial")
        member_key = spec.options.get("member_key")
        cards: list[tuple[str, str, list[StatValue], list[str]]] = []
        if member_key:
            count = self._material.person_counts(dataset_id, spec.scope).get(str(member_key), 0)
            if count < MIN_PERSON_MESSAGES:
                raise AiSampleError(
                    f"该成员有效发言 {count} 条，少于 {MIN_PERSON_MESSAGES} 条，不生成人物短评"
                )
            rows = [s for s in table.values() if s.member_key == member_key]
            title = f"{pseudo.codes[str(member_key)]} 的个人回顾"
            cards.append(("personal", title, rows, []))
        else:
            for module in spec.options.get("modules") or ["group-overview"]:
                prefixes = MODULE_STAT_PREFIXES.get(module)
                rows = [s for s in table.values() if prefixes and s.key.startswith(prefixes)]
                if rows:
                    terms = self._card_terms(module, metrics, pseudo)
                    cards.append((module, MODULE_TITLES[module], rows, terms))
        if not cards:
            raise AiSampleError("所选卡片没有可用的统计，无法生成短评")
        drafts = [
            Draft(
                title,
                microcopy.build_request(
                    config,
                    card_title=title,
                    theme_id=theme,
                    stats=stat_rows(rows),
                    terms=terms,
                    pseudo=pseudo,
                    fingerprint=fingerprint,
                ),
                config,
                {"slot": slot, "subject": member_key},
            )
            for slot, title, rows, terms in cards
        ]
        return self._factory.create_run(
            dataset_id=dataset_id,
            mode=AiMode.MICROCOPY,
            label="个人短评" if member_key else "卡片短评",
            drafts=drafts,
            budget=budget,
            confirm_mode=ConfirmMode.STRICT,
            scope=spec.scope,
            options=spec.options,
            context={
                "codes": pseudo.codes,
                "stats": stat_rows([s for _slot, _title, rows, _terms in cards for s in rows]),
                "coverage": {"statistics_only": True},
            },
            fingerprint=fingerprint,
        )

    @staticmethod
    def _card_terms(module: str, metrics: Mapping[str, Any], pseudo: Pseudonymizer) -> list[str]:
        def data(mid: str) -> dict[str, Any]:
            return (metrics.get(mid) or {}).get("data") or {}

        if module == "topics-words":
            raw = [str(w["term"]) for w in (data("word.overview").get("cloud") or [])[:5]]
        elif module == "memes-repeats":
            chains = (data("meme.overview").get("repeat") or {}).get("top_chains") or []
            raw = [str(c["text"])[:30] for c in chains[:3]]
        else:
            return []
        return [pseudo.canonical(t) for t in raw]

    # ---- mode 2 --------------------------------------------------------------------------

    def _preview_mapreduce(self, dataset_id: str, spec: PreviewSpec, budget: int) -> AiRun:
        map_cfg = self._config.require_slot(AiSlot.MAP)
        reduce_cfg = self._config.require_slot(AiSlot.REDUCE)
        fingerprint = self._material.fingerprint(dataset_id, use_captions=spec.scope.use_captions)
        reserve = reduce_cfg.max_input_tokens + reduce_cfg.max_output_tokens
        overhead = estimate_tokens(mapreduce.MAP_SYSTEM) + PROMPT_RESERVE
        left = budget - reserve
        max_batches = left // (map_cfg.max_input_tokens + map_cfg.max_output_tokens)
        batch_input = map_cfg.max_input_tokens
        if max_batches < 1:
            batch_input = left - map_cfg.max_output_tokens
            max_batches = 1
        if batch_input < max(MIN_BATCH_INPUT, overhead + 500):
            need = reserve + map_cfg.max_output_tokens + max(MIN_BATCH_INPUT, overhead + 500)
            raise AiBudgetError(
                f"预算太小：深度叙事至少需要 {need:,} token（含汇总阶段预留 {reserve:,}）",
                details={"minimum_tokens": need, "max_budget_tokens": budget},
            )

        material = self._material.load(dataset_id, spec.scope)
        if not material.messages:
            raise AiSampleError("当前范围没有有效发言")
        room = int((batch_input - overhead) * 0.93)
        packed = pack_fragments(
            material.messages,
            material.costs(),
            events=material.events,
            highlights=material.highlights,
            tz=material.tz,
            max_total_tokens=room * max_batches,
            max_block_tokens=room,
        )
        groups, lost = split_batches(
            packed.fragments, max_batch_tokens=room, max_batches=max_batches
        )
        if not groups:
            raise AiSampleError("预算内放不下任何完整的对话片段，请调高预算")
        chosen = [f for g in groups for f in g]
        dropped = packed.coverage["dropped_fragments"] + lost
        coverage = measure_coverage(material.messages, chosen, dropped=dropped, tz=material.tz)
        aliases = alias_table([mid for f in chosen for mid in f.msg_ids])
        labels = self._period_labels(groups)
        drafts = [
            Draft(
                label,
                mapreduce.build_map_request(
                    map_cfg,
                    label=label,
                    transcript=self._render(material, group, aliases),
                    fingerprint=fingerprint,
                ),
                map_cfg,
                measure_coverage(material.messages, group, dropped=0, tz=material.tz),
                evidence={aliases[mid]: mid for f in group for mid in f.msg_ids},
            )
            for label, group in zip(labels, groups, strict=True)
        ]
        counts = self._material.person_counts(dataset_id, spec.scope)
        hidden = {str(m.member_key) for m in material.members if m.hide_in_share}
        speakers = {str(material.authors[m]) for f in chosen for m in self._ids(material, f)}
        eligible = sorted(
            material.pseudo.codes[mk]
            for mk in speakers
            if counts.get(mk, 0) >= MIN_PERSON_MESSAGES and mk not in hidden
        )
        stats = self._material.stats(dataset_id, spec.scope)
        return self._factory.create_run(
            dataset_id=dataset_id,
            mode=AiMode.MAPREDUCE,
            label="深度叙事",
            drafts=drafts,
            budget=budget,
            confirm_mode=spec.confirm_mode or self._config.get_settings().default_confirm_mode,
            scope=spec.scope,
            options=spec.options,
            context={
                "codes": material.pseudo.codes,
                "stats": stat_rows([s for s in stats.values() if s.member_key is None]),
                "eligible": eligible,
                "coverage": coverage,
            },
            fingerprint=fingerprint,
            reserve=reserve,
        )

    @staticmethod
    def _ids(material: AiMaterial, fragment: Fragment) -> list[Any]:
        block = fragment.block
        return [m.msg_id for m in material.messages[block.start : block.end]]

    @staticmethod
    def _period_labels(groups: Sequence[Sequence[Fragment]]) -> list[str]:
        """Month range of each batch, numbered when one month needs several batches."""
        names = [
            g[0].month if g[0].month == g[-1].month else f"{g[0].month} 至 {g[-1].month}"
            for g in groups
        ]
        totals = Counter(names)
        seen: Counter[str] = Counter()
        out = []
        for name in names:
            seen[name] += 1
            suffix = f"（{seen[name]}/{totals[name]}）" if totals[name] > 1 else ""
            out.append(f"{name}{suffix}")
        return out

    @staticmethod
    def _render(material: AiMaterial, group: Sequence[Fragment], aliases: Mapping[str, str]) -> str:
        parts = []
        for i, f in enumerate(group, start=1):
            block = f.block
            lines = material.transcript(range(block.start, block.end), aliases)
            parts.append(f"## 片段 {i}（{KIND_LABELS[f.kind]}，{f.month}）\n{lines}")
        return "\n\n".join(parts)
