<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  api,
  type LexiconMutationResponse,
  type LexiconRuleType,
  type LexiconStateResponse,
  type MemoryArchaeologyResponse,
  type MetricEnvelopeDto,
  type PinHighlightDto,
} from "../../shared/api/client";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import type { ChartOption } from "../../shared/charts/echarts";
import EChartBox from "../../shared/components/EChartBox.vue";
import MemberName from "../../shared/components/MemberName.vue";
import { useWorkbenchStore } from "../../stores/workbench";

interface TrendEntry {
  term: string;
  curr_doc_freq: number;
  prev_doc_freq: number;
  curr_rate: number;
  prev_rate: number;
  delta_rate: number;
  growth_pct: number | null;
  sample_msg_ids: string[];
}

interface NewWordCandidate {
  term: string;
  tf: number;
  unique_users: number;
  active_days: number;
  pmi: number;
  min_entropy: number;
  score: number;
  is_mixed: boolean;
  sample_msg_ids: string[];
}

interface RepeatChainRow {
  text: string;
  length: number;
  unique_users: number;
  initiator_member_key: string;
  first_distinct_follower_key: string | null;
  anchor_msg_id: string;
}

interface NumericMemeRow {
  rank: number;
  number: string;
  count: number;
  unique_users: number;
  active_days: number;
  bare_rate: number;
  sample_msg_ids: string[];
}

interface LifecycleRow {
  term: string;
  total_doc_freq: number;
  first_period: string;
  peak_period: string;
  last_period: string;
  active_period_count: number;
  gap_periods: string[];
  stage: string;
}

const store = useWorkbenchStore();
const subTab = ref<"trends" | "lexicon" | "memory">("trends");
const granularity = ref<"daily" | "weekly" | "monthly">("monthly");

const loading = ref(false);
const localError = ref<string | null>(null);
const wordEnv = ref<MetricEnvelopeDto | null>(null);
const topicEnv = ref<MetricEnvelopeDto | null>(null);
const memeEnv = ref<MetricEnvelopeDto | null>(null);

const lexiconState = ref<LexiconStateResponse | null>(null);
const lexiconFeedback = ref<string | null>(null);
const ruleType = ref<LexiconRuleType>("merge");
const sourceTerm = ref("");
const splitTargets = ref("");
const aliasTarget = ref("");

const memoryQuery = ref("");
const memoryLoading = ref(false);
const memoryResult = ref<MemoryArchaeologyResponse | null>(null);
const pins = ref<PinHighlightDto[]>([]);

let loadSeq = 0;
let memorySeq = 0;

function memberLookup(mk: string) {
  return (
    store.memberMap[mk] ??
    memoryResult.value?.members?.[mk] ?? {
      member_key: mk,
      display_name: mk,
      latest_title: null,
      is_bot_confirmed: false,
    }
  );
}

async function loadM21Data(): Promise<void> {
  const dsId = store.activeDatasetId;
  const gId = store.activeGroupId;
  if (!dsId) {
    wordEnv.value = null;
    topicEnv.value = null;
    memeEnv.value = null;
    lexiconState.value = null;
    memoryResult.value = null;
    pins.value = [];
    return;
  }
  const seq = ++loadSeq;
  loading.value = true;
  localError.value = null;
  try {
    const fp = store.activeFilterParams();
    const [wRes, tRes, mRes, pList, lexRes] = await Promise.all([
      api.getMetrics(dsId, "word", { ...fp, include_local_assets: false }),
      api.getMetrics(dsId, "topic", { ...fp, include_local_assets: false }),
      api.getMetrics(dsId, "meme", { ...fp, include_local_assets: false }),
      api.listPins(dsId),
      gId ? api.getLexicon(gId) : Promise.resolve(null),
    ]);
    if (seq !== loadSeq || store.activeDatasetId !== dsId) return;
    wordEnv.value = wRes.metrics["word.overview"] ?? null;
    topicEnv.value = tRes.metrics["topic.trends"] ?? null;
    memeEnv.value = mRes.metrics["meme.overview"] ?? null;
    pins.value = pList;
    if (lexRes) lexiconState.value = lexRes;
  } catch (err) {
    if (seq !== loadSeq) return;
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

watch(
  () => [
    store.activeDatasetId,
    store.activeGroupId,
    store.filters.interactionScope,
    store.filters.timezone,
    store.filters.startDate,
    store.filters.endDate,
    store.filters.memberKey,
  ],
  (nextVals, prevVals) => {
    memorySeq += 1;
    memoryResult.value = null;
    memoryLoading.value = false;
    if (!prevVals || nextVals[0] !== prevVals[0]) {
      wordEnv.value = null;
      topicEnv.value = null;
      memeEnv.value = null;
      pins.value = [];
    }
    void loadM21Data();
  },
  { immediate: true },
);

const topicData = computed(() => (topicEnv.value?.data ?? null) as Record<string, unknown> | null);
const wordData = computed(() => (wordEnv.value?.data ?? null) as Record<string, unknown> | null);
const memeData = computed(() => (memeEnv.value?.data ?? null) as Record<string, unknown> | null);

const activeGranBlock = computed(() => {
  const td = topicData.value;
  if (!td) return null;
  return (td[granularity.value] ?? null) as {
    periods: { period: string; analyzable_text_count: number }[];
    series: { term: string; points: { period: string; mention_rate: number }[] }[];
    rising: TrendEntry[];
    cooling: TrendEntry[];
    new_entry: TrendEntry[];
    comeback: TrendEntry[];
  } | null;
});

const trendChartOption = computed<ChartOption | null>(() => {
  const blk = activeGranBlock.value;
  if (!blk || !blk.periods.length || !blk.series.length) return null;
  return {
    tooltip: { trigger: "axis" },
    legend: { top: 0, type: "scroll" },
    grid: { left: 48, right: 20, top: 36, bottom: 32 },
    xAxis: { type: "category", data: blk.periods.map((p) => p.period) },
    yAxis: { type: "value", name: "每千条提及率" },
    series: blk.series.slice(0, 6).map((s) => ({
      name: s.term,
      type: "line",
      smooth: true,
      data: s.points.map((pt) => pt.mention_rate),
    })),
  };
});

const memoryChartOption = computed<ChartOption | null>(() => {
  const mem = memoryResult.value;
  const curve = mem?.daily_curve ?? [];
  if (!mem || !curve.length) return null;
  return {
    tooltip: { trigger: "axis" },
    grid: { left: 45, right: 20, top: 20, bottom: 32 },
    xAxis: { type: "category", data: curve.map((d) => String(d.date)) },
    yAxis: { type: "value", name: "命中条数" },
    series: [
      {
        name: mem.query,
        type: "bar",
        itemStyle: { color: "#0f766e" },
        data: curve.map((d) => Number(d.count ?? 0)),
      },
    ],
  };
});

const newWordCandidates = computed(() => {
  const proper = topicData.value?.proper as { candidates?: NewWordCandidate[] } | undefined;
  return proper?.candidates ?? [];
});

const repeatChains = computed(() => {
  const rep = memeData.value?.repeat as { top_chains?: RepeatChainRow[] } | undefined;
  return rep?.top_chains ?? [];
});

const numericMemes = computed(() => {
  return (memeData.value?.numeric ?? []) as NumericMemeRow[];
});

const lifecycleItems = computed(() => {
  return (topicData.value?.lifecycle ?? []) as LifecycleRow[];
});

function stageLabel(stage: string): string {
  const map: Record<string, string> = {
    emerging: "新入热词",
    peaking: "冲顶期",
    sustained: "持续活跃",
    revived: "沉寂复兴",
    fading: "热度回落",
  };
  return map[stage] ?? stage;
}

const cloudItems = computed(
  () =>
    (wordData.value?.cloud ?? []) as {
      rank: number;
      term: string;
      doc_freq: number;
      tf: number;
      mention_rate: number;
      sample_msg_id: string;
    }[],
);

function applyMutationFeedback(res: LexiconMutationResponse, label: string): void {
  lexiconState.value = {
    group_id: res.group_id,
    lexicon_version: res.lexicon_version,
    rules: res.rules,
    history: res.history,
  };
  lexiconFeedback.value = `${label}完成：词库版本 v${res.lexicon_version}，重建分词索引 ${res.rebuilt_fts_token_docs} 条，失效 L2/L3 缓存 ${res.invalidated_cache_entries} 项（L1 基础统计 0 重算）。`;
  void loadM21Data();
}

async function submitRule(): Promise<void> {
  const gId = store.activeGroupId;
  if (!gId || !sourceTerm.value.trim()) return;
  localError.value = null;
  try {
    const res = await api.addLexiconRule(gId, {
      rule_type: ruleType.value,
      source_term: sourceTerm.value.trim(),
      target_terms:
        ruleType.value === "split"
          ? splitTargets.value
              .split(/[\s,，/]+/)
              .map((s) => s.trim())
              .filter(Boolean)
          : [],
      canonical_term: ruleType.value === "alias" ? aliasTarget.value.trim() : null,
    });
    if (store.activeGroupId !== gId) return;
    sourceTerm.value = "";
    splitTargets.value = "";
    aliasTarget.value = "";
    applyMutationFeedback(res, "新增规则");
  } catch (err) {
    if (store.activeGroupId !== gId) return;
    localError.value = err instanceof Error ? err.message : String(err);
  }
}

async function quickRule(type: LexiconRuleType, term: string): Promise<void> {
  const gId = store.activeGroupId;
  if (!gId) return;
  try {
    const res = await api.addLexiconRule(gId, {
      rule_type: type,
      source_term: term,
      target_terms: [],
      canonical_term: null,
    });
    if (store.activeGroupId !== gId) return;
    applyMutationFeedback(res, type === "merge" ? `合词「${term}」` : `排除「${term}」`);
  } catch (err) {
    if (store.activeGroupId !== gId) return;
    localError.value = err instanceof Error ? err.message : String(err);
  }
}

async function removeRule(ruleId: string): Promise<void> {
  const gId = store.activeGroupId;
  if (!gId) return;
  const res = await api.deleteLexiconRule(gId, ruleId);
  if (store.activeGroupId !== gId) return;
  applyMutationFeedback(res, "删除规则");
}

async function undoRule(): Promise<void> {
  const gId = store.activeGroupId;
  if (!gId) return;
  const res = await api.undoLexicon(gId);
  if (store.activeGroupId !== gId) return;
  applyMutationFeedback(res, "撤销上一步");
}

async function runMemorySearch(): Promise<void> {
  const dsId = store.activeDatasetId;
  const q = memoryQuery.value.trim();
  if (!dsId || !q) return;
  const seq = ++memorySeq;
  memoryLoading.value = true;
  localError.value = null;
  try {
    const fp = store.activeFilterParams();
    const res = await api.searchMemory(dsId, {
      q,
      interaction_scope: fp.interaction_scope,
      start_ts_ms: fp.start_ts_ms,
      end_ts_ms: fp.end_ts_ms,
      timezone: fp.timezone,
    });
    if (seq !== memorySeq || store.activeDatasetId !== dsId) return;
    memoryResult.value = res;
  } catch (err) {
    if (seq !== memorySeq || store.activeDatasetId !== dsId) return;
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    if (seq === memorySeq) memoryLoading.value = false;
  }
}

async function pinMemory(): Promise<void> {
  const dsId = store.activeDatasetId;
  const mem = memoryResult.value;
  if (!dsId || !mem || !mem.first_observed_msg_id || !mem.first_observed_ts_ms) return;
  try {
    const saved = await api.createPin(dsId, {
      source_type: "memory_term",
      title: `群聊记忆：「${mem.query}」首次观测与高峰`,
      summary: `共命中 ${mem.total_hits} 条，覆盖 ${mem.unique_speakers} 人 / ${mem.active_days} 天`,
      start_ts_ms: mem.first_observed_ts_ms,
      end_ts_ms: mem.last_observed_ts_ms ?? mem.first_observed_ts_ms,
      anchor_msg_id: mem.first_observed_msg_id,
      msg_ids: (mem.peaks ?? []).map((p) => p.anchor_msg_id),
      metadata_json: { query: mem.query, total_hits: mem.total_hits },
    });
    if (store.activeDatasetId !== dsId || saved.dataset_id !== dsId) return;
    pins.value = [saved, ...pins.value.filter((p) => p.pin_id !== saved.pin_id)];
  } catch (err) {
    if (store.activeDatasetId !== dsId) return;
    localError.value = err instanceof Error ? err.message : String(err);
  }
}

async function removePin(pinId: string): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId) return;
  try {
    await api.deletePin(dsId, pinId);
    if (store.activeDatasetId !== dsId) return;
    pins.value = pins.value.filter((p) => p.pin_id !== pinId);
  } catch (err) {
    if (store.activeDatasetId !== dsId) return;
    localError.value = err instanceof Error ? err.message : String(err);
  }
}

function formatTs(ts: number | null | undefined): string {
  if (!ts) return "-";
  return new Date(ts).toLocaleString("zh-CN", { hour12: false });
}
</script>

<template>
  <div v-if="!store.activeDatasetId" class="empty">请先选择数据集。</div>
  <div v-else class="view-stack">
    <div class="subnav">
      <button
        type="button"
        :class="{ active: subTab === 'trends' }"
        @click="subTab = 'trends'"
      >
        热词兴衰与群梗
      </button>
      <button
        type="button"
        :class="{ active: subTab === 'lexicon' }"
        @click="subTab = 'lexicon'"
      >
        群词库审核台（v{{ lexiconState?.lexicon_version ?? 1 }}）
      </button>
      <button
        type="button"
        :class="{ active: subTab === 'memory' }"
        @click="subTab = 'memory'"
      >
        群聊记忆检索（考古）
      </button>
    </div>

    <div v-if="localError" class="err-banner">{{ localError }}</div>
    <div v-if="loading" class="loading-tip">正在统计热词，消息多时第一次需要几秒…</div>

    <!-- 1. Trends & Memes -->
    <!-- Until the first result arrives, "nothing found" messages would be wrong. -->
    <template v-if="subTab === 'trends' && loading && !topicData" />
    <template v-else-if="subTab === 'trends'">
      <section class="panel">
        <div class="row-between">
          <h3>热词每千条提及率兴衰（基数：可分析文本消息）</h3>
          <div class="gran-group">
            <button
              v-for="g in ['daily', 'weekly', 'monthly'] as const"
              :key="g"
              type="button"
              :class="{ active: granularity === g }"
              @click="granularity = g"
            >
              {{ g === "daily" ? "按日" : g === "weekly" ? "按周" : "按月" }}
            </button>
          </div>
        </div>
        <AvailabilityState
          v-if="topicEnv && topicEnv.availability !== 'OK'"
          :status="topicEnv.availability"
          :reason="topicEnv.diagnostic_reason"
        />
        <EChartBox v-if="trendChartOption" :option="trendChartOption" height="280px" />
      </section>

      <section v-if="activeGranBlock" class="grid-2">
        <div class="panel">
          <h4>升温 / 新入榜（基期为 0 不报百分比）</h4>
          <table class="data-table">
            <thead>
              <tr>
                <th>词项</th>
                <th>本期/上期</th>
                <th>提及率变化</th>
                <th>例句</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in [...activeGranBlock.rising.slice(0, 6), ...activeGranBlock.new_entry.slice(0, 6)]"
                :key="item.term"
              >
                <td><strong>{{ item.term }}</strong></td>
                <td>{{ item.curr_doc_freq }} / {{ item.prev_doc_freq }}</td>
                <td>
                  +{{ item.delta_rate }}‰
                  <small v-if="item.growth_pct !== null">({{ Math.round(Number(item.growth_pct)) }}%)</small>
                  <small v-else>（新入榜）</small>
                </td>
                <td>
                  <button
                    v-if="item.sample_msg_ids[0]"
                    type="button"
                    class="link-btn"
                    @click="store.openMessageContext(item.sample_msg_ids[0], `词项「${item.term}」同期例句`)"
                  >
                    查看例句
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="panel">
          <h4>热词云 Top（单条重复不抬高提及率）</h4>
          <div class="tag-cloud">
            <button
              v-for="w in cloudItems.slice(0, 32)"
              :key="w.term"
              type="button"
              class="cloud-chip"
              @click="
                memoryQuery = w.term;
                subTab = 'memory';
                void runMemorySearch();
              "
            >
              <span>{{ w.term }}</span>
              <small>{{ w.mention_rate }}‰ · {{ w.doc_freq }}条</small>
            </button>
          </div>
        </div>
      </section>

      <section class="panel">
        <h3>多人复读接龙（已剔除单人刷屏）</h3>
        <table v-if="repeatChains.length" class="data-table">
          <thead>
            <tr>
              <th>复读文本</th>
              <th>连击数</th>
              <th>参与人数</th>
              <th>发起者</th>
              <th>首位不同跟随者</th>
              <th>上下文</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in repeatChains.slice(0, 12)" :key="c.anchor_msg_id">
              <td>{{ c.text }}</td>
              <td>{{ c.length }}</td>
              <td>{{ c.unique_users }}</td>
              <td><MemberName :member="memberLookup(c.initiator_member_key)" /></td>
              <td>
                <MemberName
                  v-if="c.first_distinct_follower_key"
                  :member="memberLookup(c.first_distinct_follower_key)"
                />
                <span v-else>-</span>
              </td>
              <td>
                <button
                  type="button"
                  class="link-btn"
                  @click="store.openMessageContext(c.anchor_msg_id, `复读链：${c.text}`)"
                >
                  回看现场
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted">当前筛选范围内暂无满足门槛（≥3 条且 ≥2 人）的多人复读链。</p>
      </section>

      <section class="grid-2">
        <div class="panel">
          <h4>数字梗榜（已过滤时间/日期/版本号/长号码）</h4>
          <table v-if="numericMemes.length" class="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>数字梗</th>
                <th>次数 / 人数 / 天数</th>
                <th>独立占比</th>
                <th>例句</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="nm in numericMemes.slice(0, 12)" :key="nm.number">
                <td>{{ nm.rank }}</td>
                <td><strong>{{ nm.number }}</strong></td>
                <td>{{ nm.count }} / {{ nm.unique_users }}人 / {{ nm.active_days }}天</td>
                <td>{{ Math.round(nm.bare_rate * 100) }}%</td>
                <td>
                  <button
                    v-if="nm.sample_msg_ids?.[0]"
                    type="button"
                    class="link-btn"
                    @click="store.openMessageContext(nm.sample_msg_ids[0], `数字梗「${nm.number}」例句`)"
                  >
                    回看
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
          <p v-else class="muted">当前筛选范围内暂无满足门槛（≥3 次、≥2 人、≥2 天）的数字梗。</p>
        </div>

        <div class="panel">
          <h4>热词生命周期明细（首现 · 峰值 · 沉寂 · 阶段）</h4>
          <table v-if="lifecycleItems.length" class="data-table">
            <thead>
              <tr>
                <th>词项</th>
                <th>阶段</th>
                <th>首现 → 峰值 → 末次</th>
                <th>活跃期/间隔</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="lc in lifecycleItems.slice(0, 12)" :key="lc.term">
                <td><strong>{{ lc.term }}</strong></td>
                <td><span class="stage-tag">{{ stageLabel(lc.stage) }}</span></td>
                <td>{{ lc.first_period }} → {{ lc.peak_period }} → {{ lc.last_period }}</td>
                <td>{{ lc.active_period_count }} 期 / 断档 {{ lc.gap_periods?.length ?? 0 }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="muted">当前筛选范围内暂无足够周期的热词生命周期数据。</p>
        </div>
      </section>
    </template>

    <!-- 2. Lexicon Audit Workbench -->
    <template v-else-if="subTab === 'lexicon'">
      <section class="panel">
        <div class="row-between">
          <h3>群词库审核台（按群持久化 · 仅重建分词索引与 L2/L3）</h3>
          <button type="button" class="btn-secondary" @click="undoRule">撤销上一步</button>
        </div>
        <p v-if="lexiconFeedback" class="ok-banner">{{ lexiconFeedback }}</p>

        <form class="lex-form" @submit.prevent="submitRule">
          <select v-model="ruleType">
            <option value="merge">合词 (merge)</option>
            <option value="split">拆词 (split)</option>
            <option value="alias">归并 (alias)</option>
            <option value="exclude">排除 (exclude)</option>
          </select>
          <input v-model="sourceTerm" placeholder="原词（如：星灯茶会）">
          <input
            v-if="ruleType === 'split'"
            v-model="splitTargets"
            placeholder="拆分子词，空格或逗号分隔"
          >
          <input
            v-if="ruleType === 'alias'"
            v-model="aliasTarget"
            placeholder="归并目标标准词"
          >
          <button type="submit" class="btn-primary">添加规则</button>
        </form>

        <h4>PMI + 左右邻字熵新词候选（{{ newWordCandidates.length }} 项）</h4>
        <table v-if="newWordCandidates.length" class="data-table">
          <thead>
            <tr>
              <th>候选词</th>
              <th>词频 / 人数 / 天数</th>
              <th>PMI / 最小邻字熵</th>
              <th>快捷审核</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="cand in newWordCandidates.slice(0, 20)" :key="cand.term">
              <td><strong>{{ cand.term }}</strong></td>
              <td>{{ cand.tf }} / {{ cand.unique_users }}人 / {{ cand.active_days }}天</td>
              <td>{{ cand.pmi }} / {{ cand.min_entropy }}</td>
              <td class="action-cell">
                <button type="button" class="link-btn" @click="quickRule('merge', cand.term)">
                  合词
                </button>
                <button type="button" class="link-btn" @click="quickRule('exclude', cand.term)">
                  排除
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted">暂无新的未登录词候选。</p>

        <h4>已生效词库规则（{{ lexiconState?.rules.length ?? 0 }} 条）</h4>
        <ul v-if="lexiconState?.rules.length" class="rule-list">
          <li v-for="r in lexiconState.rules" :key="r.rule_id">
            <span>
              <strong>[{{ r.rule_type }}]</strong> {{ r.source_term }}
              <template v-if="r.canonical_term"> → {{ r.canonical_term }}</template>
              <template v-if="r.target_terms?.length"> → {{ r.target_terms.join(" / ") }}</template>
            </span>
            <button type="button" class="link-btn" @click="removeRule(r.rule_id)">删除</button>
          </li>
        </ul>
      </section>
    </template>

    <!-- 3. Memory Archaeology -->
    <template v-else>
      <section class="panel">
        <h3>群聊记忆检索（首次出现上下文 + 跨期历史高峰 + 一键钉选）</h3>
        <form class="lex-form" @submit.prevent="runMemorySearch">
          <input v-model="memoryQuery" placeholder="输入某梗、黑话或关键词（支持中英与 Emoji）">
          <button type="submit" class="btn-primary" :disabled="memoryLoading">
            {{ memoryLoading ? "考古中…" : "开始记忆检索" }}
          </button>
        </form>

        <div v-if="memoryResult" class="memory-box">
          <div class="row-between">
            <div>
              <strong>「{{ memoryResult.query }}」</strong> 共命中 {{ memoryResult.total_hits }} 条 ·
              {{ memoryResult.unique_speakers }} 人 · {{ memoryResult.active_days }} 活跃日
            </div>
            <button
              v-if="memoryResult.first_observed_msg_id"
              type="button"
              class="btn-primary"
              @click="pinMemory"
            >
              一键钉选进候选池
            </button>
          </div>
          <p class="muted">{{ memoryResult.disclaimer }}</p>

          <div v-if="memoryResult.first_observed_msg_id" class="first-card">
            <div>
              首次观测：<strong>{{ formatTs(memoryResult.first_observed_ts_ms) }}</strong> ·
              <MemberName
                v-if="memoryResult.first_observed_member_key"
                :member="memberLookup(memoryResult.first_observed_member_key)"
              />
              <template v-if="memoryResult.first_distinct_follower_member_key">
                ｜ 首位跟用者：
                <MemberName :member="memberLookup(memoryResult.first_distinct_follower_member_key)" />
              </template>
            </div>
            <button
              type="button"
              class="link-btn"
              @click="
                store.openMessageContext(
                  memoryResult.first_observed_msg_id,
                  `「${memoryResult.query}」首次出现上下文`,
                )
              "
            >
              展开完整上下文
            </button>
          </div>

          <EChartBox v-if="memoryChartOption" :option="memoryChartOption" height="220px" />

          <div v-if="(memoryResult.peaks ?? []).length" class="peak-grid">
            <button
              v-for="pk in memoryResult.peaks ?? []"
              :key="pk.date"
              type="button"
              class="peak-card"
              @click="store.openMessageContext(pk.anchor_msg_id, `高峰日 ${pk.date}`)"
            >
              <strong>{{ pk.date }}</strong>
              <span>{{ pk.count }} 条 · {{ pk.unique_speakers }} 人</span>
            </button>
          </div>
        </div>
      </section>

      <section class="panel">
        <h4>当前数据集已钉选记忆 / 候选片段（{{ pins.length }}）</h4>
        <ul v-if="pins.length" class="rule-list">
          <li v-for="p in pins" :key="p.pin_id">
            <span>
              <strong>{{ p.title }}</strong> — {{ p.summary }}
            </span>
            <button type="button" class="link-btn" @click="removePin(p.pin_id)">取消钉选</button>
          </li>
        </ul>
        <p v-else class="muted">暂无钉选记录。</p>
      </section>
    </template>
  </div>
</template>

<style scoped>
.view-stack {
  display: grid;
  gap: 16px;
}
.subnav {
  display: flex;
  gap: 8px;
}
.subnav button,
.gran-group button {
  padding: 7px 12px;
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 8px;
  cursor: pointer;
  font-size: 13px;
}
.subnav button.active,
.gran-group button.active {
  background: #0f766e;
  color: #fff;
  border-color: #0f766e;
}
.panel {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 16px;
}
.grid-2 {
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 16px;
}
@media (max-width: 960px) {
  .grid-2 {
    grid-template-columns: 1fr;
  }
}
.row-between {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.gran-group {
  display: flex;
  gap: 6px;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.data-table th,
.data-table td {
  text-align: left;
  padding: 7px 8px;
  border-bottom: 1px solid #e2e8f0;
}
.tag-cloud {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.cloud-chip {
  display: inline-flex;
  gap: 6px;
  align-items: baseline;
  padding: 5px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 999px;
  background: #f8fafc;
  cursor: pointer;
  font-size: 12px;
}
.lex-form {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin: 10px 0 14px;
}
.lex-form input,
.lex-form select {
  height: 34px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 13px;
}
.btn-primary {
  height: 34px;
  padding: 0 14px;
  border: 0;
  border-radius: 8px;
  background: #0f766e;
  color: #fff;
  cursor: pointer;
}
.btn-secondary {
  height: 32px;
  padding: 0 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #f8fafc;
  cursor: pointer;
}
.link-btn {
  border: 1px solid #0f766e;
  color: #0f766e;
  background: #f0fdfa;
  border-radius: 6px;
  padding: 3px 8px;
  font-size: 12px;
  cursor: pointer;
}
.action-cell {
  display: flex;
  gap: 6px;
}
.stage-tag {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 11px;
  background: #e0f2fe;
  color: #0369a1;
}
.rule-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 6px;
}
.rule-list li {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 10px;
  background: #f8fafc;
  border-radius: 8px;
  font-size: 13px;
}
.first-card {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 12px;
  background: #f0fdfa;
  border: 1px solid #99f6e4;
  border-radius: 10px;
  margin: 10px 0;
  font-size: 13px;
}
.peak-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 8px;
  margin-top: 10px;
}
.peak-card {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  border-radius: 8px;
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  cursor: pointer;
  text-align: left;
}
.err-banner {
  padding: 10px 12px;
  background: #fee2e2;
  color: #991b1b;
  border-radius: 8px;
  font-size: 13px;
}
.ok-banner {
  padding: 8px 12px;
  background: #dcfce7;
  color: #166534;
  border-radius: 8px;
  font-size: 12px;
}
.loading-tip,
.muted,
.empty {
  color: #64748b;
  font-size: 13px;
}
</style>
