<script setup lang="ts">
/** When people talk: by hour of the day and by day of the week, as averages per day. */
import { computed } from "vue";
import { categoryAxis, SERIES, tooltip, valueAxis } from "../../shared/charts/theme";
import type { ChartOption } from "../../shared/charts/echarts";
import EChartBox from "../../shared/components/EChartBox.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { formatNumber, WEEKDAY_LABELS } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

const props = defineProps<{
  hourly: number[];
  weekday: { weekday: number; count: number; avg_per_occurrence: number }[];
  /** Calendar days covered, quiet ones included. */
  days: number;
}>();
const store = useWorkbenchStore();
/** Opening the messages behind a bar cannot respect the message type filter, so it is off then. */
const canOpen = computed(() => !store.filters.elemType);

const hours = computed(() => props.hourly.map((n) => n / Math.max(1, props.days)));
const weekdays = computed(() => props.weekday.map((d) => d.avg_per_occurrence));
/** Position of the largest value, or -1 when everything is zero. */
const peak = (values: number[]) => {
  const max = Math.max(0, ...values);
  return max ? values.indexOf(max) : -1;
};
const peakHour = computed(() => peak(hours.value));
const peakDay = computed(() => peak(weekdays.value));

function bars(names: string[], values: number[]): ChartOption {
  const top = peak(values);
  return {
    tooltip: {
      ...tooltip,
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (v) => `平均 ${formatNumber(Number(v), 1)} 条`,
    },
    grid: { left: 40, right: 8, top: 28, bottom: 26 },
    xAxis: categoryAxis(names),
    yAxis: valueAxis("平均每天的条数"),
    series: [
      {
        name: "发言",
        type: "bar",
        barMaxWidth: 36,
        barCategoryGap: "24%",
        cursor: canOpen.value ? "pointer" : "default",
        itemStyle: { color: SERIES[0], borderRadius: [3, 3, 0, 0] },
        data: values.map((value, i) => (i === top ? { value, itemStyle: { color: SERIES[1] } } : value)),
      },
    ],
  };
}
const hourOption = computed(() => bars(props.hourly.map((_, h) => `${h}`), hours.value));
const weekdayOption = computed(() =>
  bars(props.weekday.map((d) => WEEKDAY_LABELS[d.weekday]), weekdays.value),
);
const index = (params: unknown) => (params as { dataIndex?: number }).dataIndex ?? -1;

function openHour(params: unknown): void {
  const hour = index(params);
  if (canOpen.value && props.hourly[hour]) {
    void store.openCounted(`${hour} 点到 ${hour + 1} 点的发言`, { hour });
  }
}
function openWeekday(params: unknown): void {
  const day = props.weekday[index(params)];
  if (canOpen.value && day?.count) {
    void store.openCounted(`${WEEKDAY_LABELS[day.weekday]}的发言`, { weekday: day.weekday });
  }
}
const hint = computed(() => (canOpen.value ? "点一根柱子看原文。" : ""));
</script>

<template>
  <div class="columns">
    <PageSection
      title="一天里的变化"
      :note="peakHour < 0 ? null : `${peakHour} 点到 ${peakHour + 1} 点说话最多。${hint}`"
    >
      <EChartBox :option="hourOption" height="260px" label="一天里各小时的平均发言条数" @chart-click="openHour" />
    </PageSection>
    <PageSection
      title="一周里的变化"
      :note="peakDay < 0 ? null : `${WEEKDAY_LABELS[weekday[peakDay].weekday]}说话最多。${hint}`"
    >
      <EChartBox :option="weekdayOption" height="260px" label="一周里各天的平均发言条数" @chart-click="openWeekday" />
    </PageSection>
  </div>
</template>
