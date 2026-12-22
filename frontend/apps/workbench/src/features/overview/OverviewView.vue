<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type MetricEnvelopeDto } from "../../shared/api/client";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import type { ChartOption } from "../../shared/charts/echarts";
import EChartBox from "../../shared/components/EChartBox.vue";
import MemberName from "../../shared/components/MemberName.vue";
import { useWorkbenchStore } from "../../stores/workbench";

const store = useWorkbenchStore();
const segEnv = ref<MetricEnvelopeDto | null>(null);
let segSeq = 0;

watch(
  () => [
    store.activeDatasetId,
    store.filters.interactionScope,
    store.filters.timezone,
    store.filters.startDate,
    store.filters.endDate,
  ],
  async () => {
    const dsId = store.activeDatasetId;
    if (!dsId) {
      segEnv.value = null;
      return;
    }
    const seq = ++segSeq;
    try {
      const resp = await api.getMetrics(dsId, "time", {
        ...store.activeFilterParams(),
        include_local_assets: false,
      });
      if (seq !== segSeq || store.activeDatasetId !== dsId) return;
      segEnv.value = resp.metrics["time.segmentation"] ?? null;
    } catch {
      if (seq === segSeq) segEnv.value = null;
    }
  },
  { immediate: true },
);

const rhythmSegments = computed(
  () =>
    ((segEnv.value?.data?.segments ?? []) as {
      segment_index: number;
      label: string;
      label_zh: string;
      start_date: string;
      end_date: string;
      day_count: number;
      avg_daily_messages: number;
    }[]),
);

const overview = computed(() => store.metrics["group.overview"]);
const rhythm = computed(() => store.metrics["time.rhythm"]);
const daily = computed(() => store.metrics["time.daily"]);
const life = computed(() => store.metrics["life.activity"]);
const social = computed(() => store.metrics["social.interactions"]);

const ovData = computed(() => (overview.value?.data ?? null) as Record<string, unknown> | null);
const isDateFiltered = computed(() => Boolean(store.filters.startDate || store.filters.endDate));
/** Group message numbers count up from the start, so a high first one means missing history. */
const earlierSeq = computed(() => {
  const qa = store.metrics["qa.diagnostics"]?.data as { seq_min?: number } | null | undefined;
  return !isDateFiltered.value && (qa?.seq_min ?? 0) > 1_000 ? qa!.seq_min! : null;
});
const funnel = computed(() => (ovData.value?.funnel ?? {}) as Record<string, number>);
const dailyData = computed(() => (daily.value?.data ?? null) as Record<string, unknown> | null);
const rhythmData = computed(() => (rhythm.value?.data ?? null) as Record<string, unknown> | null);
const lifeData = computed(() => (life.value?.data ?? null) as Record<string, unknown> | null);
const socialData = computed(() => (social.value?.data ?? null) as Record<string, unknown> | null);

const busiestDay = computed(
  () => (dailyData.value?.busiest_day ?? null) as Record<string, unknown> | null,
);
const busiestMinute = computed(
  () => (dailyData.value?.busiest_minute ?? null) as Record<string, unknown> | null,
);
const calendarRows = computed(
  () =>
    ((dailyData.value?.calendar ?? []) as {
      date: string;
      count: number;
      active_speakers: number;
      start_ts_ms: number;
      end_ts_ms: number;
    }[]),
);

const heatmapOption = computed<ChartOption>(() => {
  const mat = (rhythmData.value?.heatmap_24x7 ?? []) as number[][];
  const points: [number, number, number][] = [];
  let maxVal = 1;
  for (let wd = 0; wd < mat.length; wd++) {
    for (let hr = 0; hr < (mat[wd]?.length ?? 0); hr++) {
      const val = mat[wd][hr] ?? 0;
      if (val > maxVal) maxVal = val;
      points.push([hr, wd, val]);
    }
  }
  return {
    tooltip: { position: "top" },
    grid: { top: 16, right: 16, bottom: 32, left: 46 },
    xAxis: {
      type: "category",
      data: Array.from({ length: 24 }, (_, h) => `${h}`),
      splitArea: { show: true },
    },
    yAxis: {
      type: "category",
      data: ["周一", "周二", "周三", "周四", "周五", "周六", "周日"],
      splitArea: { show: true },
    },
    visualMap: {
      min: 0,
      max: maxVal,
      show: false,
      inRange: { color: ["#f1f5f9", "#99f6e4", "#14b8a6", "#0f766e", "#115e59"] },
    },
    series: [{ type: "heatmap", data: points, emphasis: { itemStyle: { borderColor: "#0f172a" } } }],
  };
});

const dailyTrendOption = computed<ChartOption>(() => {
  const rows = calendarRows.value;
  return {
    tooltip: { trigger: "axis" },
    grid: { top: 20, right: 20, bottom: 36, left: 48 },
    xAxis: { type: "category", data: rows.map((r) => r.date) },
    yAxis: [
      { type: "value", name: "消息" },
      { type: "value", name: "活跃人数" },
    ],
    series: [
      {
        name: "有效发言",
        type: "bar",
        data: rows.map((r) => r.count),
        itemStyle: { color: "#0f766e", borderRadius: [3, 3, 0, 0] },
      },
      {
        name: "活跃人数",
        type: "line",
        yAxisIndex: 1,
        showSymbol: false,
        data: rows.map((r) => r.active_speakers),
        itemStyle: { color: "#f59e0b" },
      },
    ],
  };
});

function onDailyChartClick(rawParams: unknown): void {
  const p = rawParams as { dataIndex?: number };
  if (typeof p?.dataIndex !== "number") return;
  const row = calendarRows.value[p.dataIndex];
  if (!row || row.count === 0) return;
  void store.openWindowDrilldown(`${row.date} 当日原文（${row.count} 条）`, {
    start_ts_ms: row.start_ts_ms,
    end_ts_ms: row.end_ts_ms,
  });
}

function drillWindow(title: string, queryObj: unknown): void {
  const q = queryObj as { start_ts_ms?: number; end_ts_ms?: number } | null;
  if (!q) return;
  void store.openWindowDrilldown(title, {
    start_ts_ms: q.start_ts_ms,
    end_ts_ms: q.end_ts_ms,
  });
}

function memberLookup(mk: string) {
  return (
    store.memberMap[mk] ?? {
      member_key: mk,
      display_name: mk,
      latest_title: null,
      is_bot_confirmed: false,
    }
  );
}

const topDays = computed(
  () =>
    ((dailyData.value?.top_days ?? []) as {
      rank: number;
      date: string;
      count: number;
      drilldown_query: { start_ts_ms: number; end_ts_ms: number };
    }[]),
);

const topPairs = computed(
  () =>
    ((socialData.value?.top_mutual_pairs ?? []) as {
      rank: number;
      member_a: string;
      member_b: string;
      total: number;
      a_to_b: number;
      b_to_a: number;
    }[]),
);

const silenceGaps = computed(
  () =>
    ((lifeData.value?.top_silence_gaps ?? []) as {
      duration_hours: number;
      reviver_member_key: string;
      reviver_msg_id: string;
    }[]),
);
</script>

<template>
  <div v-if="!store.activeDatasetId" class="empty-box">请先在“导入与数据集”中导入并选择数据集。</div>
  <div v-else class="view-stack">
    <p v-if="ovData?.first_date" class="coverage">
      {{ isDateFiltered ? "筛选后" : "导出文件里" }}的记录从 {{ ovData.first_date }} 到
      {{ ovData.last_date }}，共 {{ ovData.span_calendar_days }} 天。
      <template v-if="earlierSeq">
        第一条消息的群内序号是 {{ earlierSeq.toLocaleString() }}，通常说明更早还有消息，只是这份文件没有包含。
      </template>
    </p>

    <section class="kpi-grid">
      <div class="kpi-card">
        <span class="kpi-label">有效发言</span>
        <strong class="kpi-val">{{ (funnel.valid_message_count ?? 0).toLocaleString() }}</strong>
        <span class="kpi-sub">去重规范 {{ (funnel.unique_message_count ?? 0).toLocaleString() }}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">可分析文本</span>
        <strong class="kpi-val">{{
          (funnel.analyzable_text_message_count ?? 0).toLocaleString()
        }}</strong>
        <span class="kpi-sub">
          text {{ (funnel.text_elem_message_count ?? 0).toLocaleString() }} · md
          {{ (funnel.markdown_elem_message_count ?? 0).toLocaleString() }}
        </span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">观察发言人数</span>
        <strong class="kpi-val">{{ ovData?.speaker_count ?? 0 }}</strong>
        <span class="kpi-sub">人均 {{ ovData?.avg_per_speaker ?? 0 }} 条</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">活跃日 / 自然日</span>
        <strong class="kpi-val">
          {{ ovData?.active_days ?? 0 }} / {{ ovData?.span_calendar_days ?? 0 }}
        </strong>
        <span class="kpi-sub">
          自然日均 {{ ovData?.avg_per_calendar_day ?? 0 }} · 活跃日均
          {{ ovData?.avg_per_active_day ?? 0 }}
        </span>
      </div>
      <div
        v-if="busiestDay"
        class="kpi-card kpi-card--clickable"
        @click="drillWindow(`最忙自然日 ${busiestDay.date}`, busiestDay.drilldown_query)"
      >
        <span class="kpi-label">最忙自然日（点击下钻原文）</span>
        <strong class="kpi-val">{{ busiestDay.count }}</strong>
        <span class="kpi-sub">{{ busiestDay.date }}</span>
      </div>
      <div
        v-if="busiestMinute"
        class="kpi-card kpi-card--clickable"
        @click="drillWindow(`最忙自然分钟 ${busiestMinute.minute}`, busiestMinute.drilldown_query)"
      >
        <span class="kpi-label">最忙自然分钟（点击下钻原文）</span>
        <strong class="kpi-val">{{ busiestMinute.count }}</strong>
        <span class="kpi-sub">{{ busiestMinute.minute }}</span>
      </div>
    </section>

    <section class="panel-grid">
      <div class="panel">
        <div class="panel-head">
          <h3>24 小时 × 星期热力图</h3>
          <AvailabilityState v-if="rhythm" :status="rhythm.availability" />
        </div>
        <EChartBox v-if="rhythmData" :option="heatmapOption" height="270px" />
      </div>

      <div class="panel">
        <div class="panel-head">
          <h3>逐日自然月历与活跃人数（点击柱子下钻原文）</h3>
          <AvailabilityState v-if="daily" :status="daily.availability" />
        </div>
        <EChartBox
          v-if="calendarRows.length"
          :option="dailyTrendOption"
          height="270px"
          @chart-click="onDailyChartClick"
        />
      </div>
    </section>

    <section v-if="segEnv" class="panel">
      <div class="panel-head">
        <h3>群聊节奏变点分段（≥30 自然日且 ≥15 活跃日启用）</h3>
        <AvailabilityState :status="segEnv.availability" :reason="segEnv.diagnostic_reason" />
      </div>
      <div v-if="rhythmSegments.length" class="seg-strip">
        <div
          v-for="seg in rhythmSegments"
          :key="seg.segment_index"
          class="seg-pill"
          :class="`seg-pill--${seg.label}`"
        >
          <strong>阶段 {{ seg.segment_index }} · {{ seg.label_zh }}</strong>
          <span>{{ seg.start_date }} ～ {{ seg.end_date }}（{{ seg.day_count }} 天）</span>
          <small>日均 {{ seg.avg_daily_messages }} 条</small>
        </div>
      </div>
    </section>

    <section class="panel-grid">
      <div class="panel">
        <h3>高峰自然日 Top 10（点击秒级下钻）</h3>
        <ol class="rank-list">
          <li
            v-for="d in topDays"
            :key="d.date"
            class="rank-row rank-row--click"
            @click="drillWindow(`${d.date} 高峰日原文`, d.drilldown_query)"
          >
            <span class="rank-num">#{{ d.rank }}</span>
            <span class="rank-main">{{ d.date }}</span>
            <strong>{{ d.count }} 条</strong>
          </li>
        </ol>
      </div>

      <div class="panel">
        <div class="panel-head">
          <h3>明确互动与四分对账</h3>
          <AvailabilityState v-if="social" :status="social.availability" />
        </div>
        <div v-if="socialData" class="partition-row">
          <span>全部: <strong>{{ (socialData.partition as Record<string, number>).all }}</strong></span>
          <span>纯成员: <strong>{{ (socialData.partition as Record<string, number>).human_only }}</strong></span>
          <span>人机: <strong>{{ (socialData.partition as Record<string, number>).bot_human }}</strong></span>
          <span>机器间: <strong>{{ (socialData.partition as Record<string, number>).bot_bot }}</strong></span>
        </div>
        <ol class="rank-list">
          <li v-for="p in topPairs.slice(0, 8)" :key="`${p.member_a}-${p.member_b}`" class="rank-row">
            <span class="rank-num">#{{ p.rank }}</span>
            <span class="rank-main">
              <MemberName :member="memberLookup(p.member_a)" /> ↔
              <MemberName :member="memberLookup(p.member_b)" />
            </span>
            <strong>{{ p.total }}</strong>
          </li>
        </ol>
      </div>

      <div class="panel">
        <h3>最长沉默与破冰记录（点击查看破冰上下文）</h3>
        <ol class="rank-list">
          <li
            v-for="(gap, idx) in silenceGaps.slice(0, 8)"
            :key="gap.reviver_msg_id"
            class="rank-row rank-row--click"
            @click="store.openMessageContext(gap.reviver_msg_id, `沉默 ${gap.duration_hours} 小时后破冰`)"
          >
            <span class="rank-num">#{{ idx + 1 }}</span>
            <span class="rank-main">
              <MemberName :member="memberLookup(gap.reviver_member_key)" />
            </span>
            <strong>{{ gap.duration_hours }} h</strong>
          </li>
        </ol>
      </div>
    </section>
  </div>
</template>

<style scoped>
.coverage {
  margin: 0;
  font-size: 13px;
  color: #475569;
}
.view-stack {
  display: grid;
  gap: 16px;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  gap: 12px;
}
.kpi-card {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.kpi-card--clickable {
  cursor: pointer;
  border-color: #99f6e4;
  background: #f0fdfa;
}
.kpi-label {
  font-size: 12px;
  color: #64748b;
}
.kpi-val {
  font-size: 22px;
  font-variant-numeric: tabular-nums;
}
.kpi-sub {
  font-size: 11px;
  color: #64748b;
}
.panel-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
}
.panel {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 16px;
}
.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
h3 {
  margin: 0 0 10px;
  font-size: 15px;
}
.panel-head h3 {
  margin: 0;
}
.partition-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  padding: 8px 10px;
  background: #f8fafc;
  border-radius: 8px;
  font-size: 12px;
  margin-bottom: 10px;
}
.rank-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 6px;
}
.rank-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 8px;
  background: #f8fafc;
  font-size: 13px;
}
.rank-row--click {
  cursor: pointer;
}
.rank-row--click:hover {
  background: #f0fdfa;
}
.rank-num {
  width: 28px;
  font-weight: 700;
  color: #0f766e;
}
.rank-main {
  flex: 1;
}
.empty-box {
  padding: 36px;
  text-align: center;
  color: #64748b;
}
.seg-strip {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 10px;
}
.seg-pill {
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  background: #f8fafc;
  border: 1px solid #cbd5e1;
}
.seg-pill--burst {
  background: #fef2f2;
  border-color: #fca5a5;
}
.seg-pill--revival {
  background: #f0fdfa;
  border-color: #5eead4;
}
.seg-pill--quiet {
  background: #f1f5f9;
  border-color: #cbd5e1;
}
</style>
