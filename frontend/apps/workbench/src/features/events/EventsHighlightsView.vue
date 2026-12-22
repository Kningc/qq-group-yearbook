<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  api,
  type EventReplayResponse,
  type HighlightCandidatesResponse,
  type TimelinesResponse,
} from "../../shared/api/client";
import AiReadButton from "../../shared/ai/AiReadButton.vue";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import type { ChartOption } from "../../shared/charts/echarts";
import EChartBox from "../../shared/components/EChartBox.vue";
import MemberName from "../../shared/components/MemberName.vue";
import { useWorkbenchStore } from "../../stores/workbench";

interface TimelineEntry {
  item_kind: string;
  item_key: string;
  label: string;
  total_uses: number;
  unique_adopters: number;
  cross_day_recurrence_days: number;
  first_observed_ts_ms: number;
  first_observed_member_key: string;
  first_observed_msg_id: string;
  first_distinct_follower_member_key: string | null;
  peak_date: string;
  peak_count: number;
  revived: boolean;
  daily_points?: { date: string; count: number; unique_users: number }[];
  propagation_edges: { from_member: string; to_member: string; msg_id: string }[];
}

const store = useWorkbenchStore();
const subTab = ref<"events" | "timelines" | "highlights">("events");
const timelineKind = ref<"memes" | "topics" | "stickers">("memes");

const loading = ref(false);
const localError = ref<string | null>(null);
const actionNotice = ref<string | null>(null);
const eventsRes = ref<EventReplayResponse | null>(null);
const timelinesRes = ref<TimelinesResponse | null>(null);
const highlightsRes = ref<HighlightCandidatesResponse | null>(null);

const renameDrafts = ref<Record<string, string>>({});
const mergeTargetId = ref<string>("");
const brokenStickers = ref<Record<string, boolean>>({});
const selectedTimelineKey = ref<string>("");
let loadSeq = 0;

function currentCommonParams() {
  const fp = store.activeFilterParams();
  return {
    interaction_scope: fp.interaction_scope,
    start_ts_ms: fp.start_ts_ms,
    end_ts_ms: fp.end_ts_ms,
    timezone: fp.timezone,
  };
}

function memberLookup(mk: string) {
  return (
    eventsRes.value?.members?.[mk] ??
    timelinesRes.value?.members?.[mk] ??
    highlightsRes.value?.members?.[mk] ??
    store.memberMap[mk] ?? {
      member_key: mk,
      display_name: mk,
      latest_title: null,
      is_bot_confirmed: false,
    }
  );
}

async function loadAll(): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId) {
    eventsRes.value = null;
    timelinesRes.value = null;
    highlightsRes.value = null;
    return;
  }
  const seq = ++loadSeq;
  loading.value = true;
  localError.value = null;
  try {
    const fp = store.activeFilterParams();
    const common = {
      interaction_scope: fp.interaction_scope,
      start_ts_ms: fp.start_ts_ms,
      end_ts_ms: fp.end_ts_ms,
      timezone: fp.timezone,
    };
    const [ev, tl, hl] = await Promise.all([
      api.getEvents(dsId, common),
      api.getTimelines(dsId, { ...common, kind: "all" }),
      api.getHighlightCandidates(dsId, common),
    ]);
    if (seq !== loadSeq || store.activeDatasetId !== dsId) return;
    eventsRes.value = ev;
    timelinesRes.value = tl;
    highlightsRes.value = hl;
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
    store.filters.interactionScope,
    store.filters.timezone,
    store.filters.startDate,
    store.filters.endDate,
  ],
  (nextVals, prevVals) => {
    brokenStickers.value = {};
    actionNotice.value = null;
    if (!prevVals || nextVals[0] !== prevVals[0]) {
      eventsRes.value = null;
      timelinesRes.value = null;
      highlightsRes.value = null;
      renameDrafts.value = {};
      mergeTargetId.value = "";
      selectedTimelineKey.value = "";
    }
    void loadAll();
  },
  { immediate: true },
);

const eventList = computed(() => eventsRes.value?.events ?? []);
const highlightList = computed(() => highlightsRes.value?.candidates ?? []);
const activeTimelineItems = computed<TimelineEntry[]>(() => {
  const tl = timelinesRes.value;
  if (!tl) return [];
  return (tl[timelineKind.value] ?? []) as unknown as TimelineEntry[];
});

const selectedTimelineItem = computed<TimelineEntry | null>(() => {
  const items = activeTimelineItems.value;
  if (!items.length) return null;
  return items.find((i) => i.item_key === selectedTimelineKey.value) ?? items[0];
});

const timelineChartOption = computed<ChartOption | null>(() => {
  const item = selectedTimelineItem.value;
  const pts = item?.daily_points ?? [];
  if (!item || !pts.length) return null;
  return {
    tooltip: { trigger: "axis" },
    legend: { top: 0 },
    grid: { left: 44, right: 44, top: 32, bottom: 28 },
    xAxis: { type: "category", data: pts.map((p) => p.date) },
    yAxis: [
      { type: "value", name: "出现次数" },
      { type: "value", name: "参与人数" },
    ],
    series: [
      {
        name: "出现次数",
        type: "bar",
        itemStyle: { color: "#0f766e" },
        data: pts.map((p) => p.count),
      },
      {
        name: "扩散人数",
        type: "line",
        yAxisIndex: 1,
        smooth: true,
        itemStyle: { color: "#d97706" },
        data: pts.map((p) => p.unique_users),
      },
    ],
  };
});

async function renameEvent(eventId: string): Promise<void> {
  const dsId = store.activeDatasetId;
  const title = (renameDrafts.value[eventId] ?? "").trim();
  if (!dsId || !title) return;
  const res = await api.applyEventOverride(
    dsId,
    { action: "rename", target_key: eventId, payload: { title } },
    currentCommonParams(),
  );
  if (store.activeDatasetId !== dsId) return;
  eventsRes.value = res;
  actionNotice.value = `已重命名事件为「${title}」并持久化。`;
}

async function splitEvent(eventId: string, startMs: number, endMs: number): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId || endMs <= startMs) return;
  const mid = Math.floor((startMs + endMs) / 2);
  const res = await api.applyEventOverride(
    dsId,
    { action: "split", target_key: eventId, payload: { split_ts_ms: mid } },
    currentCommonParams(),
  );
  if (store.activeDatasetId !== dsId) return;
  eventsRes.value = res;
  actionNotice.value = "已按中点拆分该事件并持久化。";
}

async function mergeEvent(eventId: string): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId || !mergeTargetId.value || mergeTargetId.value === eventId) return;
  const res = await api.applyEventOverride(
    dsId,
    { action: "merge", target_key: eventId, payload: { other_event_id: mergeTargetId.value } },
    currentCommonParams(),
  );
  if (store.activeDatasetId !== dsId) return;
  eventsRes.value = res;
  mergeTargetId.value = "";
  actionNotice.value = "已合并两个事件并持久化。";
}

async function excludeSoftEdge(edgeId: string): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId) return;
  const res = await api.applyEventOverride(
    dsId,
    { action: "exclude_relay", target_key: edgeId, payload: {} },
    currentCommonParams(),
  );
  if (store.activeDatasetId !== dsId) return;
  eventsRes.value = res;
  actionNotice.value = "已排除误匹配话题接力软边。";
}

async function pinItem(payload: {
  source_type: string;
  title: string;
  summary: string;
  start_ts_ms: number;
  end_ts_ms: number;
  anchor_msg_id: string | null;
  msg_ids: string[];
  metadata_json: Record<string, unknown>;
}): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId) return;
  await api.createPin(dsId, payload);
  if (store.activeDatasetId !== dsId) return;
  actionNotice.value = `已钉选「${payload.title}」进候选池。`;
  void loadAll();
}

function formatTs(ts: number): string {
  return new Date(ts).toLocaleString("zh-CN", { hour12: false });
}
</script>

<template>
  <div v-if="!store.activeDatasetId" class="empty">请先选择数据集。</div>
  <div v-else class="view-stack">
    <div class="subnav">
      <button type="button" :class="{ active: subTab === 'events' }" @click="subTab = 'events'">
        事件回放与平行话题（{{ eventList.length }}）
      </button>
      <button
        type="button"
        :class="{ active: subTab === 'timelines' }"
        @click="subTab = 'timelines'"
      >
        梗 / 话题 / 贴纸传播时间线
      </button>
      <button
        type="button"
        :class="{ active: subTab === 'highlights' }"
        @click="subTab = 'highlights'"
      >
        名场面候选池（{{ highlightList.length }}）
      </button>
    </div>

    <div v-if="localError" class="err-banner">{{ localError }}</div>
    <div v-if="actionNotice" class="ok-banner">{{ actionNotice }}</div>
    <div v-if="loading" class="muted">正在回放事件窗口、平行线程与传播路径…</div>

    <!-- 1. Event Replay -->
    <template v-if="subTab === 'events'">
      <AvailabilityState
        v-if="eventsRes && eventsRes.availability !== 'OK'"
        :status="eventsRes.availability"
        :reason="eventsRes.diagnostic_reason"
      />
      <section v-for="ev in eventList" :key="ev.event_id" class="panel">
        <div class="row-between">
          <div>
            <h3>
              {{ ev.title }}
              <span v-if="ev.is_user_edited" class="tag-edited">已人工修订</span>
            </h3>
            <small class="muted">
              {{ formatTs(ev.start_ts_ms) }} ～ {{ formatTs(ev.end_ts_ms) }} ·
              {{ ev.message_count }} 条 · {{ ev.unique_speakers }} 人 · 峰值 Z={{ ev.peak_z_score }}
              · 平行话题 {{ ev.parallel_thread_count }} 条 · 最大引用深度 {{ ev.max_reply_depth }}
            </small>
          </div>
          <div class="actions">
            <button
              type="button"
              class="btn-primary"
              @click="
                pinItem({
                  source_type: 'event',
                  title: ev.title,
                  summary: `${ev.message_count} 条发言 · ${ev.unique_speakers} 人参与`,
                  start_ts_ms: ev.start_ts_ms,
                  end_ts_ms: ev.end_ts_ms,
                  anchor_msg_id: ev.core_msg_ids?.[0] ?? null,
                  msg_ids: ev.core_msg_ids ?? [],
                  metadata_json: { event_id: ev.event_id },
                })
              "
            >
              一键钉选
            </button>
          </div>
        </div>

        <div class="edit-bar">
          <input
            v-model="renameDrafts[ev.event_id]"
            placeholder="输入新事件名"
          >
          <button type="button" class="link-btn" @click="renameEvent(ev.event_id)">重命名</button>
          <button
            type="button"
            class="link-btn"
            @click="splitEvent(ev.event_id, ev.start_ts_ms, ev.end_ts_ms)"
          >
            中点拆分
          </button>
          <select v-model="mergeTargetId">
            <option value="">选择合并目标事件…</option>
            <option
              v-for="other in eventList.filter((o) => o.event_id !== ev.event_id)"
              :key="other.event_id"
              :value="other.event_id"
            >
              {{ other.title }}
            </option>
          </select>
          <button type="button" class="link-btn" @click="mergeEvent(ev.event_id)">合并</button>
        </div>

        <AiReadButton
          :request="{ target: 'event', event_id: ev.event_id, ...currentCommonParams() }"
          label="用 AI 解读这个事件"
        />

        <div v-if="(ev.threads ?? []).length" class="thread-grid">
          <div
            v-for="th in (ev.threads ?? [])"
            :key="String(th.thread_id)"
            class="thread-card"
          >
            <strong>
              并行线程 {{ th.thread_id }}（{{ th.msg_count }} 条 · 硬引用 {{ th.hard_edge_count }} /
              软接话 {{ th.soft_edge_count }}）
            </strong>
            <div class="chips">
              <span
                v-for="mk in (th.participants as string[])"
                :key="mk"
                class="chip"
              >
                <MemberName :member="memberLookup(mk)" />
              </span>
            </div>
            <div class="muted">
              关键词：{{ ((th.top_terms as string[]) ?? []).join("、") || "无" }}
            </div>
            <button
              type="button"
              class="link-btn"
              @click="store.openMessageContext(String(th.root_msg_id), `${ev.title} · 线程起点`)"
            >
              回看线程原文
            </button>
          </div>
        </div>

        <div v-if="(ev.relay_edges ?? []).some((e) => e.edge_kind === 'soft_relay')" class="soft-box">
          <small class="muted">算法推测软接话边（可点击排除误匹配）：</small>
          <div class="chips">
            <button
              v-for="re in (ev.relay_edges ?? []).filter((e) => e.edge_kind === 'soft_relay').slice(0, 6)"
              :key="String(re.edge_id)"
              type="button"
              class="soft-chip"
              @click="excludeSoftEdge(String(re.edge_id))"
            >
              匹配词 {{ ((re.matched_terms as string[]) ?? []).join("/") }} · 置信度 {{ re.confidence }} ✕
            </button>
          </div>
        </div>
      </section>
    </template>

    <!-- 2. Propagation Timelines -->
    <template v-else-if="subTab === 'timelines' && timelinesRes">
      <section class="panel">
        <div class="row-between">
          <h3>传播时间线（已剔除单人刷屏）</h3>
          <div class="subnav">
            <button
              type="button"
              :class="{ active: timelineKind === 'memes' }"
              @click="timelineKind = 'memes'"
            >
              短梗 ({{ timelinesRes.memes?.length ?? 0 }})
            </button>
            <button
              type="button"
              :class="{ active: timelineKind === 'topics' }"
              @click="timelineKind = 'topics'"
            >
              话题词 ({{ timelinesRes.topics?.length ?? 0 }})
            </button>
            <button
              type="button"
              :class="{ active: timelineKind === 'stickers' }"
              @click="timelineKind = 'stickers'"
            >
              表情包贴纸 ({{ timelinesRes.stickers?.length ?? 0 }})
            </button>
          </div>
        </div>
        <p class="muted">{{ timelinesRes.disclaimer }}</p>

        <div class="tl-grid">
          <div
            v-for="item in activeTimelineItems"
            :key="item.item_key"
            class="tl-card"
            :class="{ 'tl-card--selected': selectedTimelineItem?.item_key === item.item_key }"
          >
            <div v-if="item.item_kind === 'sticker' && store.activeGroupId" class="thumb-box">
              <img
                v-if="!brokenStickers[item.item_key]"
                :src="api.assetThumbnailUrl(store.activeGroupId, item.item_key, 180)"
                :alt="item.label"
                class="thumb-img"
                @error="brokenStickers[item.item_key] = true"
              >
              <div v-else class="thumb-placeholder">本地缺图 · 保留名次</div>
            </div>
            <strong>
              {{ item.label }}
              <span v-if="item.revived" class="tag-revived">沉寂后复兴</span>
            </strong>
            <div class="muted">
              总使用 {{ item.total_uses }} 次 · 扩散 {{ item.unique_adopters }} 人 · 跨
              {{ item.cross_day_recurrence_days }} 天 · 峰值 {{ item.peak_date }} ({{ item.peak_count }})
            </div>
            <div class="tl-meta">
              首次观测：<MemberName :member="memberLookup(item.first_observed_member_key)" />
              <template v-if="item.first_distinct_follower_member_key">
                → 首位跟用：<MemberName :member="memberLookup(item.first_distinct_follower_member_key)" />
              </template>
            </div>
            <div class="actions">
              <button
                type="button"
                class="link-btn"
                @click="
                  store.openMessageContext(item.first_observed_msg_id, `「${item.label}」首次观测现场`)
                "
              >
                查看首次观测原文
              </button>
              <button
                type="button"
                class="link-btn"
                @click="selectedTimelineKey = item.item_key"
              >
                传播趋势与路径
              </button>
            </div>
          </div>
        </div>
      </section>

      <section v-if="selectedTimelineItem" class="panel">
        <div class="row-between">
          <h3>「{{ selectedTimelineItem.label }}」传播趋势与扩散路径子图</h3>
          <small class="muted">
            峰值 {{ selectedTimelineItem.peak_date }}（{{ selectedTimelineItem.peak_count }} 次） ·
            传播边 {{ selectedTimelineItem.propagation_edges?.length ?? 0 }} 条
          </small>
        </div>
        <EChartBox v-if="timelineChartOption" :option="timelineChartOption" height="230px" />
        <h4>传播路径子图明细（按成员首次跟用顺序）</h4>
        <ul v-if="(selectedTimelineItem.propagation_edges ?? []).length" class="edge-list">
          <li
            v-for="(edge, idx) in (selectedTimelineItem.propagation_edges ?? []).slice(0, 20)"
            :key="`${edge.from_member}-${edge.to_member}-${idx}`"
          >
            <span>
              <MemberName :member="memberLookup(edge.from_member)" /> →
              <MemberName :member="memberLookup(edge.to_member)" />
            </span>
            <button
              type="button"
              class="link-btn"
              @click="
                store.openMessageContext(
                  edge.msg_id,
                  `「${selectedTimelineItem.label}」扩散节点原文`,
                )
              "
            >
              查看现场
            </button>
          </li>
        </ul>
        <p v-else class="muted">暂无可展示的跨成员传播路径边。</p>
      </section>
    </template>

    <!-- 3. Highlight Candidate Pool -->
    <template v-else-if="subTab === 'highlights'">
      <section class="panel">
        <h3>年度 / 阶段名场面候选池（可用于回顾工坊与 AI）</h3>
        <AvailabilityState
          v-if="highlightsRes && highlightsRes.availability !== 'OK'"
          :status="highlightsRes.availability"
          :reason="highlightsRes.diagnostic_reason"
        />
        <div class="hl-grid">
          <div v-for="hl in highlightList" :key="hl.candidate_id" class="hl-card">
            <div class="row-between">
              <strong>{{ hl.title }}</strong>
              <span class="score-badge">综合分 {{ hl.score }}</span>
            </div>
            <small class="muted">
              {{ formatTs(hl.start_ts_ms) }} · {{ hl.message_count }} 条 · {{ hl.unique_users }} 人 ·
              引用深度 {{ hl.max_reply_depth }} · 复读 {{ hl.max_repeat_chain }} · 贴纸
              {{ hl.sticker_count }}
            </small>
            <div class="chips">
              <span v-for="r in (hl.trigger_reasons ?? [])" :key="r" class="chip">{{ r }}</span>
            </div>
            <div class="actions">
              <button
                type="button"
                class="link-btn"
                @click="store.openMessageContext(hl.anchor_msg_id, hl.title)"
              >
                回看片段
              </button>
              <button
                type="button"
                class="btn-primary"
                :disabled="hl.is_pinned"
                @click="
                  pinItem({
                    source_type: 'highlight_candidate',
                    title: hl.title,
                    summary: (hl.trigger_reasons ?? []).join('；'),
                    start_ts_ms: hl.start_ts_ms,
                    end_ts_ms: hl.end_ts_ms,
                    anchor_msg_id: hl.anchor_msg_id,
                    msg_ids: hl.sample_msg_ids ?? [],
                    metadata_json: { candidate_id: hl.candidate_id, score: hl.score },
                  })
                "
              >
                {{ hl.is_pinned ? "已钉选" : "钉选进回顾" }}
              </button>
            </div>
          </div>
        </div>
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
  flex-wrap: wrap;
}
.subnav button {
  padding: 7px 12px;
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 8px;
  cursor: pointer;
  font-size: 13px;
}
.subnav button.active {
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
.row-between {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.edit-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin: 10px 0;
}
.edit-bar input,
.edit-bar select {
  height: 30px;
  padding: 0 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
}
.thread-grid,
.tl-grid,
.hl-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(270px, 1fr));
  gap: 12px;
  margin-top: 12px;
}
.thread-card,
.tl-card,
.hl-card {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  border-radius: 10px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 13px;
}
.thumb-box {
  height: 110px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #fff;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
}
.thumb-img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}
.thumb-placeholder {
  font-size: 12px;
  color: #94a3b8;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.chip {
  background: #f0fdfa;
  border: 1px solid #99f6e4;
  color: #115e59;
  border-radius: 999px;
  padding: 2px 8px;
  font-size: 12px;
}
.soft-box {
  margin-top: 10px;
}
.soft-chip {
  background: #fffbeb;
  border: 1px solid #fcd34d;
  color: #92400e;
  border-radius: 999px;
  padding: 3px 8px;
  font-size: 11px;
  cursor: pointer;
}
.actions {
  display: flex;
  gap: 8px;
}
.btn-primary {
  height: 30px;
  padding: 0 12px;
  border: 0;
  border-radius: 7px;
  background: #0f766e;
  color: #fff;
  cursor: pointer;
  font-size: 12px;
}
.btn-primary:disabled {
  opacity: 0.55;
  cursor: default;
}
.link-btn {
  border: 1px solid #0f766e;
  color: #0f766e;
  background: #f0fdfa;
  border-radius: 6px;
  padding: 4px 8px;
  font-size: 12px;
  cursor: pointer;
  align-self: flex-start;
}
.score-badge,
.tag-edited,
.tag-revived {
  background: #fef3c7;
  color: #92400e;
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
}
.tl-meta {
  font-size: 12px;
}
.tl-card--selected {
  border-color: #0f766e;
  box-shadow: 0 0 0 1px #0f766e;
}
.edge-list {
  list-style: none;
  padding: 0;
  margin: 8px 0 0;
  display: grid;
  gap: 6px;
}
.edge-list li {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 7px 10px;
  background: #f8fafc;
  border-radius: 8px;
  font-size: 13px;
}
.err-banner {
  padding: 10px 12px;
  background: #fee2e2;
  color: #991b1b;
  border-radius: 8px;
}
.ok-banner {
  padding: 8px 12px;
  background: #dcfce7;
  color: #166534;
  border-radius: 8px;
  font-size: 12px;
}
.muted,
.empty {
  color: #64748b;
  font-size: 12px;
}
</style>
