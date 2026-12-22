<script setup lang="ts">
import { computed } from "vue";
import type { CompositionDeltaDto, MetricDeltaDto } from "../../shared/api/client";
import PageSection from "../../shared/components/PageSection.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import {
  formatNumber,
  formatPercent,
  formatSigned,
  formatSignedPercent,
} from "../../shared/labels";

const props = defineProps<{
  metrics: MetricDeltaDto[];
  composition: CompositionDeltaDto[];
  labelA: string;
  labelB: string;
}>();

const HEADLINE = ["valid_message_count", "calendar_daily_avg", "speaker_count", "per_capita"];
const UNIT_SUFFIX: Record<string, string> = {
  per_day: "（每天）",
  per_member: "（每人）",
  per_100: "（每百条发言）",
};
const headline = computed(() =>
  HEADLINE.flatMap((k) => props.metrics.filter((m) => m.key === k)),
);

function show(m: MetricDeltaDto, value: number | null | undefined): string {
  return m.unit === "ratio" ? formatPercent(value) : formatNumber(value);
}
function points(share: number | null | undefined): string {
  return share === null || share === undefined ? "—" : `${formatSigned(share * 100, 1)} 个百分点`;
}
function delta(m: MetricDeltaDto): string {
  return m.unit === "ratio" ? points(m.delta) : formatSigned(m.delta);
}
function pct(m: MetricDeltaDto): string {
  if (m.pct_reason === "BASE_ZERO") return `${props.labelA}为 0，不计算`;
  if (m.pct_reason) return "不适用";
  return formatSignedPercent(m.pct_change);
}
</script>

<template>
  <PageSection title="规模与结构">
    <StatRow>
      <StatTile
        v-for="m in headline"
        :key="m.key"
        :data-metric="m.key"
        :label="m.label"
        :value="show(m, m.value_b)"
        :note="`${labelA} ${show(m, m.value_a)}，${delta(m)}${m.delta === null ? '' : `（${pct(m)}）`}`"
      />
    </StatRow>
    <div class="columns">
      <el-table :data="metrics">
        <el-table-column label="指标" min-width="130">
          <template #default="{ row }">{{ row.label }}{{ UNIT_SUFFIX[row.unit] ?? "" }}</template>
        </el-table-column>
        <el-table-column :label="labelA" align="right" min-width="76">
          <template #default="{ row }">{{ show(row as MetricDeltaDto, row.value_a) }}</template>
        </el-table-column>
        <el-table-column :label="labelB" align="right" min-width="76">
          <template #default="{ row }">{{ show(row as MetricDeltaDto, row.value_b) }}</template>
        </el-table-column>
        <el-table-column label="差值" align="right" min-width="100">
          <template #default="{ row }">{{ delta(row as MetricDeltaDto) }}</template>
        </el-table-column>
        <el-table-column label="变化" align="right" min-width="90">
          <template #default="{ row }">{{ pct(row as MetricDeltaDto) }}</template>
        </el-table-column>
      </el-table>
      <el-table :data="composition">
        <el-table-column prop="label" label="消息构成" min-width="100" />
        <el-table-column :label="labelA" align="right" min-width="116">
          <template #default="{ row }">{{ row.count_a.toLocaleString() }}，{{ formatPercent(row.share_a) }}</template>
        </el-table-column>
        <el-table-column :label="labelB" align="right" min-width="116">
          <template #default="{ row }">{{ row.count_b.toLocaleString() }}，{{ formatPercent(row.share_b) }}</template>
        </el-table-column>
        <el-table-column label="占比变化" align="right" min-width="116">
          <template #default="{ row }">{{ points(row.delta_share) }}</template>
        </el-table-column>
      </el-table>
    </div>
  </PageSection>
</template>
