<script setup lang="ts">
import { computed } from "vue";
import type { BucketAttributionDto } from "../../shared/api/client";
import { categoryAxis, legend, SERIES, TEXT, tooltip, valueAxis } from "../../shared/charts/theme";
import type { ChartOption } from "../../shared/charts/echarts";
import EChartBox from "../../shared/components/EChartBox.vue";
import EvidenceCount from "../../shared/components/EvidenceCount.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { formatNumber, formatPercent, formatSigned, WEEKDAY_LABELS } from "../../shared/labels";

type Side = "a" | "b";
type Bucket = BucketAttributionDto["buckets"][number];
const SIDES: Side[] = ["a", "b"];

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
function count(b: Bucket, side: Side): number {
  return side === "a" ? b.count_a : b.count_b;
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
    grid: { left: 48, right: 12, top: 40, bottom: 28 },
    legend,
    tooltip: {
      ...tooltip,
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (v: unknown) => show(typeof v === "number" ? v : null),
    },
    xAxis: categoryAxis(props.data.buckets.map((b) => name(b.bucket))),
    yAxis: valueAxis("", { axisLabel: { color: TEXT, formatter: (v: number) => show(v) } }),
    series: [series("a", props.labelA, SERIES[0]), series("b", props.labelB, SERIES[1])],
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
  <PageSection :title="title" :note="measure === 'share' ? '各时段占本侧发言的比例。' : `平均每天的发言条数。${summary}`">
    <EChartBox :option="option" height="260px" :label="title" @chart-click="onClick" />
    <el-collapse>
      <el-collapse-item title="查看数据表">
        <el-table :data="data.buckets">
          <el-table-column label="时段" min-width="80">
            <template #default="{ row }">{{ name(row.bucket) }}</template>
          </el-table-column>
          <el-table-column
            v-for="side in SIDES"
            :key="side"
            :label="`${side === 'a' ? labelA : labelB}条数`"
            align="right"
            min-width="96"
          >
            <template #default="{ row }">
              <EvidenceCount
                v-if="drillable"
                :count="count(row as Bucket, side)"
                :label="`${side === 'a' ? labelA : labelB} ${name(row.bucket)}`"
                @open="emit('drill', row.bucket, side)"
              />
              <template v-else>{{ count(row as Bucket, side).toLocaleString() }}</template>
            </template>
          </el-table-column>
          <el-table-column
            v-for="side in SIDES"
            :key="`${side}-value`"
            :label="`${side === 'a' ? labelA : labelB}${measure === 'share' ? '占比' : '日均'}`"
            align="right"
            min-width="96"
          >
            <template #default="{ row }">{{ show(value(row as Bucket, side)) }}</template>
          </el-table-column>
        </el-table>
      </el-collapse-item>
    </el-collapse>
  </PageSection>
</template>
