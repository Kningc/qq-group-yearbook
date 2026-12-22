<script setup lang="ts">
import { computed } from "vue";
import type { BucketAttributionDto } from "../../shared/api/client";
import type { ChartOption } from "../../shared/charts/echarts";
import EChartBox from "../../shared/components/EChartBox.vue";
import { formatNumber, formatPercent, formatSigned, WEEKDAY_LABELS } from "../../shared/labels";
import EvidenceCount from "./EvidenceCount.vue";

type Side = "a" | "b";
type Bucket = BucketAttributionDto["buckets"][number];

const props = withDefaults(
  defineProps<{
    title: string;
    axis: "hour" | "weekday";
    data: BucketAttributionDto;
    labelA: string;
    labelB: string;
    measure?: "per_day" | "share";
    drillable?: boolean;
  }>(),
  { measure: "per_day", drillable: false },
);
const emit = defineEmits<{ (e: "drill", bucket: number, side: Side): void }>();

function name(bucket: number): string {
  return props.axis === "weekday"
    ? WEEKDAY_LABELS[bucket]
    : `${String(bucket).padStart(2, "0")}:00`;
}
function value(b: Bucket, side: Side): number | null {
  const v =
    props.measure === "share"
      ? side === "a"
        ? b.share_a
        : b.share_b
      : side === "a"
        ? b.per_day_a
        : b.per_day_b;
  return v ?? null;
}
function show(v: number | null): string {
  return props.measure === "share" ? formatPercent(v) : formatNumber(v);
}
function change(bucket: number): string {
  const b = props.data.buckets[bucket];
  return props.data.rank_basis === "delta"
    ? `${formatSigned(b.delta)} 条`
    : `日均 ${formatSigned(b.delta_per_day)} 条`;
}

const summary = computed(() => {
  const up = props.data.top_increase[0];
  const down = props.data.top_decrease[0];
  const parts = [];
  if (up !== undefined) parts.push(`增加最多的是 ${name(up)}（${change(up)}）`);
  if (down !== undefined) parts.push(`减少最多的是 ${name(down)}（${change(down)}）`);
  return parts.length ? `${parts.join("，")}。` : "各时段没有增减。";
});

const option = computed<ChartOption>(() => {
  const series = (side: Side, label: string, color: string) => ({
    name: label,
    type: "bar" as const,
    data: props.data.buckets.map((b) => value(b, side)),
    itemStyle: { color, borderRadius: [4, 4, 0, 0] },
    barMaxWidth: 16,
    barGap: "15%",
    cursor: props.drillable ? "pointer" : "default",
  });
  return {
    grid: { left: 48, right: 12, top: 36, bottom: 28 },
    legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 12 },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (v: unknown) => show(typeof v === "number" ? v : null),
    },
    xAxis: {
      type: "category",
      data: props.data.buckets.map((b) => name(b.bucket)),
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      splitLine: { lineStyle: { color: "#e2e8f0" } },
      axisLabel: { formatter: (v: number) => show(v) },
    },
    series: [series("a", props.labelA, "#2563eb"), series("b", props.labelB, "#d97706")],
  };
});

function onClick(params: unknown): void {
  if (!props.drillable) return;
  const p = params as { dataIndex?: number; seriesIndex?: number };
  if (p.dataIndex === undefined) return;
  emit("drill", p.dataIndex, p.seriesIndex === 0 ? "a" : "b");
}
</script>

<template>
  <section class="panel">
    <h3>{{ title }}</h3>
    <p class="hint">
      {{ measure === "share" ? "各时段占本侧有效发言的比例。" : "平均每天的有效发言条数。" }}
      {{ measure === "share" ? "" : summary }}
    </p>
    <EChartBox :option="option" height="240px" @chart-click="onClick" />
    <details>
      <summary>查看数据表</summary>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>时段</th>
              <th class="num">{{ labelA }}条数</th>
              <th class="num">{{ labelB }}条数</th>
              <th class="num">{{ labelA }}{{ measure === "share" ? "占比" : "日均" }}</th>
              <th class="num">{{ labelB }}{{ measure === "share" ? "占比" : "日均" }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="b in data.buckets" :key="b.bucket">
              <td>{{ name(b.bucket) }}</td>
              <td class="num">
                <EvidenceCount
                  v-if="drillable"
                  :count="b.count_a"
                  :label="`${labelA} ${name(b.bucket)}`"
                  @open="emit('drill', b.bucket, 'a')"
                />
                <template v-else>{{ b.count_a.toLocaleString() }}</template>
              </td>
              <td class="num">
                <EvidenceCount
                  v-if="drillable"
                  :count="b.count_b"
                  :label="`${labelB} ${name(b.bucket)}`"
                  @open="emit('drill', b.bucket, 'b')"
                />
                <template v-else>{{ b.count_b.toLocaleString() }}</template>
              </td>
              <td class="num">{{ show(value(b, "a")) }}</td>
              <td class="num">{{ show(value(b, "b")) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </section>
</template>

<style scoped src="./compare.css"></style>
