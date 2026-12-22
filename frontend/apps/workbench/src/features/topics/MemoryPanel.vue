<script setup lang="ts">
/** Where a word came from: first use, who followed, and the days it peaked. */
import { computed, ref, watch } from "vue";
import { api } from "../../shared/api/client";
import { categoryAxis, SERIES, tooltip, valueAxis } from "../../shared/charts/theme";
import type { ChartOption } from "../../shared/charts/echarts";
import EChartBox from "../../shared/components/EChartBox.vue";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import RankList from "../../shared/components/RankList.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useMembers } from "../../shared/composables/useMembers";
import { usePins } from "../../shared/composables/usePins";
import { formatNumber } from "../../shared/labels";
import { formatMinute, periodRange } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

const term = defineModel<string>("term", { required: true });
const store = useWorkbenchStore();
const typed = ref(term.value);

const { data, busy, error, reload } = useDatasetQuery(
  "memory",
  () => {
    const { interaction_scope, start_ts_ms, end_ts_ms, timezone } = store.activeFilterParams();
    return { q: term.value, interaction_scope, start_ts_ms, end_ts_ms, timezone };
  },
  api.searchMemory,
  { enabled: () => Boolean(term.value) },
);
/** While another word loads, the previous word's answer must not stay under the new name. */
const result = computed(() => (term.value && data.value?.query === term.value ? data.value : null));
const member = useMembers(() => result.value?.members);
const { pins, add, remove } = usePins();

const option = computed<ChartOption | null>(() => {
  const curve = result.value?.daily_curve ?? [];
  if (!curve.length) return null;
  return {
    tooltip: { ...tooltip, trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 44, right: 12, top: 30, bottom: 28 },
    xAxis: categoryAxis(curve.map((d) => String(d.date))),
    yAxis: valueAxis("条数", { minInterval: 1 }),
    series: [
      {
        name: "提到的条数",
        type: "bar",
        barMaxWidth: 24,
        itemStyle: { color: SERIES[0], borderRadius: [3, 3, 0, 0] },
        data: curve.map((d) => Number(d.count ?? 0)),
      },
    ],
  };
});

function pin(): void {
  const r = result.value;
  if (!r?.first_observed_msg_id || !r.first_observed_ts_ms) return;
  void add({
    source_type: "memory_term",
    title: `“${r.query}”的来历`,
    summary: `共提到 ${r.total_hits} 次，${r.unique_speakers} 人在 ${r.active_days} 天里说过`,
    start_ts_ms: r.first_observed_ts_ms,
    end_ts_ms: r.last_observed_ts_ms ?? r.first_observed_ts_ms,
    anchor_msg_id: r.first_observed_msg_id,
    msg_ids: (r.peaks ?? []).map((p) => p.anchor_msg_id),
    metadata_json: { query: r.query, total_hits: r.total_hits },
  });
}

function openDay(date: string): void {
  const range = periodRange(date, store.filters.timezone);
  if (!range) return;
  void store.openWindowDrilldown(`${date} 提到“${term.value}”的消息`, {
    ...range,
    q: term.value,
    everything: true,
  });
}

watch(term, (next) => (typed.value = next));
watch(
  () => store.activeDatasetId,
  () => (term.value = ""),
);
</script>

<template>
  <div class="page-stack">
    <form class="cluster" data-testid="memory-form" @submit.prevent="term = typed.trim()">
      <el-input
        v-model="typed"
        class="search"
        size="large"
        clearable
        placeholder="一个梗、黑话或表情"
        aria-label="要查的词"
      />
      <el-button native-type="submit" type="primary" size="large" :disabled="!typed.trim()" :loading="busy">
        查来历
      </el-button>
    </form>
    <ErrorNotice :message="error" :retry="reload" />
    <el-skeleton v-if="busy && !result" animated :rows="6" />

    <PageSection v-if="result" :title="`“${result.query}”`" :note="result.disclaimer">
      <template v-if="result.first_observed_msg_id" #actions>
        <el-button @click="store.openMessageContext(result.first_observed_msg_id, `第一次提到“${result.query}”`)">
          看第一次出现的现场
        </el-button>
        <el-button type="primary" @click="pin">收藏到回顾</el-button>
      </template>
      <el-empty v-if="!result.total_hits" description="没有人说过这个词" />
      <template v-else>
        <StatRow>
          <StatTile label="一共提到" :value="`${formatNumber(result.total_hits)} 次`" :note="`分布在 ${result.active_days} 天`" />
          <StatTile label="说过的人" :value="`${result.unique_speakers} 人`" />
          <StatTile
            label="记录里第一次"
            :value="formatMinute(result.first_observed_ts_ms, store.filters.timezone).slice(0, 10)"
            :note="result.first_observed_member_key ? member(result.first_observed_member_key).display_name : null"
          />
          <StatTile
            v-if="result.first_distinct_follower_member_key"
            label="第一个跟着说的"
            :value="member(result.first_distinct_follower_member_key).display_name"
          />
        </StatRow>
        <EChartBox v-if="option" :option="option" height="240px" label="每天提到这个词的条数" />
        <div v-if="result.peaks?.length" class="stack">
          <h3 class="subhead">说得最多的几天</h3>
          <RankList
            :id="(p) => p.date"
            :items="result.peaks"
            :value="(p) => p.count"
            :text="(p) => `${p.count} 条，${p.unique_speakers} 人`"
            :action="(p) => `看 ${p.date} 的原文`"
            @open="openDay($event.date)"
          >
            <template #default="{ item }"><span class="figure">{{ item.date }}</span></template>
          </RankList>
        </div>
      </template>
    </PageSection>

    <PageSection :title="`已收藏的片段（${pins?.length ?? 0}）`" note="在回顾工坊里可以把它们放进报告。">
      <ul v-if="pins?.length" class="plain-list plain-list--ruled" data-testid="pins">
        <li v-for="p in pins" :key="p.pin_id" class="cluster cluster--between">
          <span><strong>{{ p.title }}</strong><br><span class="note">{{ p.summary }}</span></span>
          <el-button link type="danger" @click="remove(p.pin_id)">取消收藏</el-button>
        </li>
      </ul>
      <p v-else class="note">还没有收藏。</p>
    </PageSection>
  </div>
</template>

<style scoped>
.search {
  flex: 0 1 420px;
}
</style>
