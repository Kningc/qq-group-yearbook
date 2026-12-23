<script setup lang="ts">
import { computed } from "vue";
import { categoryAxis, HEAT, stackedDaily, TEXT, tooltip } from "../../shared/charts/theme";
import type { ChartOption } from "../../shared/charts/echarts";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import EChartBox from "../../shared/components/EChartBox.vue";
import MemberName from "../../shared/components/MemberName.vue";
import AiNoteCard from "../../shared/ai/AiNoteCard.vue";
import PageSection from "../../shared/components/PageSection.vue";
import RankList from "../../shared/components/RankList.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import { useMetrics } from "../../shared/composables/useDatasetQuery";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber, WEEKDAY_LABELS } from "../../shared/labels";
import { formatHours } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";
import RhythmBars from "./RhythmBars.vue";

interface TimeWindow {
  start_ts_ms: number;
  end_ts_ms: number;
}
interface Overview {
  funnel: Record<string, number>;
  first_date: string | null;
  last_date: string | null;
  span_calendar_days: number;
  active_days: number;
  speaker_count: number;
  avg_per_speaker: number;
  avg_per_calendar_day: number;
}
interface Daily {
  calendar: ({ date: string; count: number; active_speakers: number } & TimeWindow)[];
  busiest_day: { date: string; count: number; drilldown_query: TimeWindow } | null;
  busiest_minute: { minute: string; count: number; drilldown_query: TimeWindow } | null;
  top_days: { rank: number; date: string; count: number; drilldown_query: TimeWindow }[];
}
interface Rhythm {
  heatmap_24x7: number[][];
  hourly: number[];
  weekday: { weekday: number; count: number; avg_per_occurrence: number }[];
}
interface Pair {
  rank: number;
  member_a: string;
  member_b: string;
  total: number;
}
interface Gap {
  duration_hours: number;
  reviver_member_key: string;
  reviver_msg_id: string;
}
interface Segment {
  segment_index: number;
  label: string;
  label_zh: string;
  start_date: string;
  end_date: string;
  day_count: number;
  avg_daily_messages: number;
}

const store = useWorkbenchStore();
const member = useMembers();
const time = useMetrics("time");

function data<T>(id: string) {
  return computed(() => (store.metrics[id]?.data ?? null) as T | null);
}
const overview = data<Overview>("group.overview");
const daily = data<Daily>("time.daily");
const rhythm = data<Rhythm>("time.rhythm");
const social = data<{ partition: Record<string, number>; top_mutual_pairs: Pair[] }>("social.interactions");
const life = data<{ top_silence_gaps: Gap[] }>("life.activity");
const quality = data<{ seq_min?: number }>("qa.diagnostics");
const segmentation = computed(() => time.envelope("time.segmentation"));
const segments = computed(() => (segmentation.value?.data?.segments ?? []) as Segment[]);

const socialNote = computed(() => {
  const p = social.value?.partition;
  if (!p) return null;
  const bots = p.bot_human ? `，其中 ${formatNumber(p.bot_human)} 次是和机器人` : "";
  return `按 @ 和引用回复计算，共 ${formatNumber(p.all)} 次${bots}。`;
});

const waiting = computed(() => !overview.value && store.loading);
const dateFiltered = computed(() => Boolean(store.filters.startDate || store.filters.endDate));
/** Group message numbers count up from the start, so a high first one means missing history. */
const isPartial = computed(() => {
  const ds = store.datasets.find((d) => d.dataset_id === store.activeDatasetId);
  return ds?.start_ts_ms != null || ds?.end_ts_ms != null;
});
const historyMissing = computed(
  () => !dateFiltered.value && !isPartial.value && (quality.value?.seq_min ?? 0) > 1_000,
);
const calendar = computed(() => daily.value?.calendar ?? []);

const dailyOption = computed<ChartOption>(() =>
  stackedDaily(
    calendar.value.map((d) => d.date),
    { name: "发言条数", data: calendar.value.map((d) => d.count) },
    { name: "发言人数", data: calendar.value.map((d) => d.active_speakers) },
    calendar.value.findIndex((d) => d.date === daily.value?.busiest_day?.date),
  ),
);

const heatmapOption = computed<ChartOption>(() => {
  const rows = rhythm.value?.heatmap_24x7 ?? [];
  const points = rows.flatMap((hours, day) => hours.map((n, hour) => [hour, day, n]));
  return {
    tooltip: {
      ...tooltip,
      formatter: (p) => {
        const [hour, day, count] = (p as unknown as { value: number[] }).value;
        return `${WEEKDAY_LABELS[day]} ${hour}:00–${hour}:59<br><b>${count.toLocaleString()}</b> 条`;
      },
    },
    grid: { top: 4, right: 4, bottom: 58, left: 40 },
    xAxis: categoryAxis(
      Array.from({ length: 24 }, (_, h) => `${h}`),
      { axisLine: { show: false } },
    ),
    yAxis: categoryAxis([...WEEKDAY_LABELS], { inverse: true, axisLine: { show: false } }),
    visualMap: {
      min: 0,
      max: Math.max(1, ...points.map((p) => p[2])),
      orient: "horizontal",
      left: 40,
      bottom: 0,
      itemWidth: 10,
      itemHeight: 90,
      text: ["多", "少"],
      textStyle: { color: TEXT },
      inRange: { color: HEAT },
    },
    series: [
      { type: "heatmap", data: points, itemStyle: { borderColor: "#fff", borderWidth: 2, borderRadius: 3 } },
    ],
  };
});

function openWindow(title: string, range: TimeWindow): void {
  void store.openWindowDrilldown(title, { start_ts_ms: range.start_ts_ms, end_ts_ms: range.end_ts_ms });
}
function openChartDay(params: unknown): void {
  const day = calendar.value[(params as { dataIndex?: number }).dataIndex ?? -1];
  if (day?.count) openWindow(`${day.date} 的聊天`, day);
}
</script>

<template>
  <div class="page-stack">
    <div class="stack">
      <p v-if="overview?.first_date" class="coverage">
        {{ dateFiltered ? "筛选范围" : "记录" }}从 <strong>{{ overview.first_date }}</strong> 到
        <strong>{{ overview.last_date }}</strong>，共 {{ overview.span_calendar_days }} 天。
        <span v-if="isPartial && !dateFiltered" class="note">这个数据集只取了一段时间，其余消息不在统计里。</span>
        <span v-if="historyMissing" class="note">
          更早的消息没有包含在导出文件里，重新导出后可以合并进来。
        </span>
      </p>
      <StatRow>
        <StatTile
          label="发言"
          :value="formatNumber(overview?.funnel.valid_message_count ?? 0)"
          :note="`平均每天 ${formatNumber(overview?.avg_per_calendar_day ?? 0, 0)} 条`"
          :loading="waiting"
        />
        <StatTile
          label="发言的人"
          :value="overview?.speaker_count ?? 0"
          :note="`平均每人 ${formatNumber(overview?.avg_per_speaker ?? 0, 0)} 条`"
          :loading="waiting"
        />
        <StatTile
          label="有人说话的日子"
          :value="`${overview?.active_days ?? 0} 天`"
          :note="`共 ${overview?.span_calendar_days ?? 0} 天`"
          :loading="waiting"
        />
        <StatTile
          v-if="waiting || daily?.busiest_day"
          label="最热闹的一天"
          :value="`${formatNumber(daily?.busiest_day?.count ?? 0)} 条`"
          :note="daily?.busiest_day?.date"
          :loading="waiting"
          open="看当天原文"
          @open="daily?.busiest_day && openWindow(`${daily.busiest_day.date} 的聊天`, daily.busiest_day.drilldown_query)"
        />
        <StatTile
          v-if="waiting || daily?.busiest_minute"
          label="最热闹的一分钟"
          :value="`${formatNumber(daily?.busiest_minute?.count ?? 0)} 条`"
          :note="daily?.busiest_minute?.minute"
          :loading="waiting"
          open="看这一分钟"
          @open="daily?.busiest_minute && openWindow(`${daily.busiest_minute.minute} 的聊天`, daily.busiest_minute.drilldown_query)"
        />
      </StatRow>
    </div>
    <PageSection title="群史">
      <AiNoteCard
        kind="overview"
        target="group"
        ask="让 AI 写一篇群史"
        hint="根据“事件与名场面”里 AI 整理过的内容来写，要先整理几个"
      />
    </PageSection>

    <PageSection title="每天的消息" note="点一根柱子可以看当天的原文，橙色是最热闹的一天。">
      <EChartBox
        v-if="calendar.length"
        :option="dailyOption"
        height="340px"
        label="每天的发言条数和发言人数"
        @chart-click="openChartDay"
      />
      <el-skeleton v-else-if="waiting" animated :rows="6" />
      <el-empty v-else description="这个范围内没有发言" />
    </PageSection>

    <RhythmBars
      v-if="rhythm && overview"
      :hourly="rhythm.hourly"
      :weekday="rhythm.weekday"
      :days="overview.span_calendar_days"
    />

    <div class="columns">
      <PageSection title="一周作息" note="把上面两张图合起来看：一格是某一天的某个小时，颜色越深说得越多。">
        <EChartBox v-if="rhythm" :option="heatmapOption" height="320px" label="一周内各小时的发言条数" />
        <el-skeleton v-else-if="waiting" animated :rows="6" />
        <p v-else class="note">这个范围内没有发言。</p>
      </PageSection>

      <PageSection title="活跃度的变化" note="按每天的消息量自动分成几个阶段，条形是平均每天的条数。">
        <AvailabilityState
          v-if="segmentation"
          :status="segmentation.availability"
          :reason="segmentation.diagnostic_reason"
        />
        <RankList
          v-if="segments.length"
          :id="(s) => String(s.segment_index)"
          :items="segments"
          :value="(s) => s.avg_daily_messages"
          :text="(s) => `${formatNumber(s.avg_daily_messages, 0)} 条/天`"
        >
          <template #default="{ item }">
            {{ item.label_zh }}
            <span class="note segment-dates">{{ item.start_date }} 至 {{ item.end_date }}，{{ item.day_count }} 天</span>
          </template>
        </RankList>
        <el-skeleton v-else-if="time.busy.value" animated :rows="5" />
      </PageSection>
    </div>

    <div v-if="overview" class="columns">
      <PageSection title="最热闹的日子" note="点一天看原文。">
        <RankList
          :id="(d) => d.date"
          :items="daily?.top_days ?? []"
          :rank="(d) => d.rank"
          :value="(d) => d.count"
          :action="(d) => `看 ${d.date} 的原文`"
          @open="openWindow(`${$event.date} 的聊天`, $event.drilldown_query)"
        >
          <template #default="{ item }"><span class="figure">{{ item.date }}</span></template>
        </RankList>
      </PageSection>

      <PageSection title="互动最多的两个人" :note="socialNote">
        <RankList
          :id="(p) => p.member_a + p.member_b"
          :items="social?.top_mutual_pairs.slice(0, 10) ?? []"
          :rank="(p) => p.rank"
          :value="(p) => p.total"
          :text="(p) => `${formatNumber(p.total)} 次`"
        >
          <template #default="{ item }">
            <MemberName :member="member(item.member_a)" plain /> 和
            <MemberName :member="member(item.member_b)" plain />
          </template>
        </RankList>
      </PageSection>

      <PageSection title="最长的沉默" note="名字是打破沉默的人，点开看当时说了什么。">
        <RankList
          :id="(g) => g.reviver_msg_id"
          :items="life?.top_silence_gaps.slice(0, 10) ?? []"
          :value="(g) => g.duration_hours"
          :text="(g) => formatHours(g.duration_hours)"
          :action="() => '看沉默结束时的原文'"
          @open="store.openMessageContext($event.reviver_msg_id, `安静 ${formatHours($event.duration_hours)}之后`)"
        >
          <template #default="{ item }"><MemberName :member="member(item.reviver_member_key)" plain /></template>
        </RankList>
      </PageSection>
    </div>
  </div>
</template>

<style scoped>
.coverage {
  margin: 0;
  font-size: 15px;
}
.segment-dates {
  display: block;
}
</style>
