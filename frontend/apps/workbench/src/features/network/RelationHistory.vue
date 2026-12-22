<script setup lang="ts">
import { computed, ref } from "vue";
import { api } from "../../shared/api/client";
import { categoryAxis, legend, SERIES, tooltip, valueAxis } from "../../shared/charts/theme";
import type { ChartOption } from "../../shared/charts/echarts";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import EChartBox from "../../shared/components/EChartBox.vue";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import RankList from "../../shared/components/RankList.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber, formatPercent } from "../../shared/labels";
import { useGroupFilters } from "../../shared/composables/useGroupFilters";

defineEmits<{ (e: "pair", a: string, b: string): void }>();

interface Period {
  period: string;
  total_weight: number;
  community_count: number;
  is_complete?: boolean;
  covered_days?: number;
  core_members?: { member_key: string; pagerank: number }[];
  top_pairs?: { member_a: string; member_b: string; weight: number }[];
}
interface Trajectory {
  member_a: string;
  member_b: string;
  points: { period: string; per_day: number }[];
}

const { data, busy, error, reload } = useDatasetQuery(
  "network-evolution",
  useGroupFilters(),
  api.getNetworkEvolution,
);
const member = useMembers(() => data.value?.members);
const chosen = ref<string | null>(null);

const periods = computed(() => (data.value?.periods ?? []) as unknown as Period[]);
const current = computed(
  () => periods.value.find((p) => p.period === chosen.value) ?? periods.value.at(-1) ?? null,
);
/** Period name, with the covered days when the records do not span the whole month. */
function label(p: Period): string {
  return p.is_complete === false ? `${p.period}（仅 ${p.covered_days} 天）` : p.period;
}

const option = computed<ChartOption | null>(() => {
  const lines = ((data.value?.pair_trajectories ?? []) as unknown as Trajectory[]).slice(0, 6);
  if (!lines.length || !periods.value.length) return null;
  return {
    color: [...SERIES],
    tooltip: {
      ...tooltip,
      trigger: "axis",
      valueFormatter: (v) => `平均每天 ${formatNumber(Number(v))} 次`,
    },
    legend,
    grid: { left: 44, right: 16, top: 60, bottom: 28 },
    xAxis: categoryAxis(periods.value.map(label), { boundaryGap: false }),
    yAxis: valueAxis("平均每天互动次数"),
    series: lines.map((t) => ({
      name: `${member(t.member_a).display_name} 和 ${member(t.member_b).display_name}`,
      type: "line",
      showSymbol: false,
      lineStyle: { width: 2 },
      emphasis: { focus: "series" },
      data: t.points.map((p) => p.per_day),
    })),
  };
});
const months = computed(() => (data.value?.touched_months ?? []).join("、"));
</script>

<template>
  <ErrorNotice :message="error" :retry="reload" />
  <el-skeleton v-if="!data && busy" animated :rows="10" />
  <AvailabilityState
    v-else-if="data && data.availability !== 'OK'"
    :status="data.availability"
    :reason="data.diagnostic_reason"
  />
  <div v-else-if="data" class="page-stack">
    <PageSection title="来往最多的搭档">
      <template #note>
        <template v-if="data.granularity === 'monthly'">
          按每天平均次数比较，没有覆盖整月的月份会注明实际天数。
        </template>
        <template v-else>
          数据涉及 {{ months }}。完整的月份不足 2 个，改为每 {{ data.window_days }} 天一段。<template
            v-if="data.excluded_partial_days"
          >
            最后 {{ data.excluded_partial_days }} 天不满一段，没有计入。
          </template>
        </template>
      </template>
      <EChartBox v-if="option" :option="option" height="340px" label="主要搭档平均每天的互动次数" />
    </PageSection>

    <PageSection v-if="current" title="某一段时间里">
      <template #actions>
        <el-select
          :model-value="current.period"
          aria-label="选择时间段"
          class="period"
          @update:model-value="chosen = $event"
        >
          <el-option v-for="p in periods" :key="p.period" :value="p.period" :label="label(p)" />
        </el-select>
      </template>
      <p class="note">
        共 {{ formatNumber(current.total_weight) }} 次互动，自动分出 {{ current.community_count }} 个圈子。
      </p>
      <div class="columns">
        <div class="stack">
          <h3 class="subhead">影响力最高的人</h3>
          <RankList
            :id="(m) => m.member_key"
            :items="current.core_members ?? []"
            :value="(m) => m.pagerank"
            :text="(m) => formatPercent(m.pagerank)"
          >
            <template #default="{ item }"><MemberName :member="member(item.member_key)" plain /></template>
          </RankList>
        </div>
        <div class="stack">
          <h3 class="subhead">互动最多的搭档</h3>
          <RankList
            :id="(p) => p.member_a + p.member_b"
            :items="current.top_pairs ?? []"
            :value="(p) => p.weight"
            :text="(p) => `${formatNumber(p.weight)} 次`"
            :action="() => '看这两个人的详情'"
            @open="$emit('pair', $event.member_a, $event.member_b)"
          >
            <template #default="{ item }">
              <MemberName :member="member(item.member_a)" plain /> 和
              <MemberName :member="member(item.member_b)" plain />
            </template>
          </RankList>
        </div>
      </div>
    </PageSection>
  </div>
</template>

<style scoped>
.period {
  width: 200px;
}
</style>
