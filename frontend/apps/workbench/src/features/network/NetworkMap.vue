<script setup lang="ts">
import { computed, ref, useTemplateRef } from "vue";
import { api } from "../../shared/api/client";
import { NEUTRAL, SERIES } from "../../shared/charts/theme";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import RankList from "../../shared/components/RankList.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber, formatPercent } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import NetworkGraph, { type GraphEdge, type GraphNode } from "./NetworkGraph.vue";
import { useGroupFilters } from "../../shared/composables/useGroupFilters";

defineEmits<{ (e: "pair", a: string, b: string): void }>();

const LAYERS = [
  { value: "merged", label: "@ 和引用合计" },
  { value: "at", label: "只看 @" },
  { value: "reply", label: "只看引用回复" },
  { value: "mutual", label: "双方都有回应" },
  { value: "repeat", label: "一起复读" },
  { value: "lexical_sim", label: "用词相似" },
] as const;
const LAYOUTS = [
  { value: "cose", label: "自动分布" },
  { value: "concentric", label: "同心圆" },
  { value: "circle", label: "环形" },
] as const;

const store = useWorkbenchStore();
const filters = useGroupFilters();
const layer = ref<(typeof LAYERS)[number]["value"]>("merged");
const layout = ref<(typeof LAYOUTS)[number]["value"]>("cose");
const minWeight = ref(1);
const graph = useTemplateRef("graph");

const similarity = computed(() => layer.value === "lexical_sim");
const { data, busy, error, reload } = useDatasetQuery(
  "network",
  () => ({
    ...filters(),
    layer: layer.value,
    // Similarity runs from 0 to 1, so the message threshold cannot apply to it.
    min_weight: similarity.value ? 0.15 : minWeight.value,
  }),
  api.getNetwork,
);
const member = useMembers(() => data.value?.members);

const nodes = computed(() => (data.value?.nodes ?? []) as unknown as GraphNode[]);
const edges = computed(() => (data.value?.view_edges ?? []) as unknown as GraphEdge[]);
const summary = computed(() => (data.value?.summary ?? {}) as Record<string, number>);
const circles = computed(() =>
  [...new Set(nodes.value.map((n) => n.community_id))].filter((id) => id !== null).sort((a, b) => a - b),
);
function color(id: number | null): string {
  return SERIES[circles.value.indexOf(id as number)] ?? NEUTRAL;
}
function circleName(id: number | null): string {
  const place = circles.value.indexOf(id as number);
  return place < 0 ? "没有互动" : `圈子 ${place + 1}`;
}
const strongest = computed(() => [...edges.value].sort((a, b) => b.weight - a.weight).slice(0, 15));
const weightText = (e: GraphEdge) =>
  similarity.value ? formatPercent(e.weight, 0) : `${formatNumber(e.weight)} 次`;

function save(): void {
  graph.value?.savePng(
    `network_${store.activeDatasetId}_${store.filters.interactionScope}_${layer.value}.png`,
  );
}
</script>

<template>
  <ErrorNotice :message="error" :retry="reload" />
  <el-skeleton v-if="!data && busy" animated :rows="12" />
  <div v-else-if="data" class="page-stack">
    <PageSection
      title="谁和谁说话"
      note="圆越大互动越多，线越粗来往越多，颜色是自动分出的圈子。点一个人只看他的关系，点一条线看两个人的详情。"
    >
      <template #actions>
        <el-button @click="save">保存为图片</el-button>
      </template>
      <div class="cluster cluster--end">
        <label class="labelled">
          互动方式
          <el-select v-model="layer" aria-label="互动方式" class="pick">
            <el-option v-for="l in LAYERS" :key="l.value" v-bind="l" />
          </el-select>
        </label>
        <label class="labelled">
          排列
          <el-select v-model="layout" aria-label="排列" class="pick pick--small">
            <el-option v-for="l in LAYOUTS" :key="l.value" v-bind="l" />
          </el-select>
        </label>
        <label v-if="!similarity" class="labelled">
          至少来往几次
          <el-input-number v-model="minWeight" :min="1" :max="500" aria-label="至少来往几次" class="pick--small" />
        </label>
        <p class="note">显示 {{ edges.length }} 条关系，共 {{ data.total_layer_edges }} 条</p>
      </div>
      <AvailabilityState :status="data.availability" :reason="data.diagnostic_reason" />
      <NetworkGraph
        ref="graph"
        v-loading="busy"
        :nodes="nodes"
        :edges="edges"
        :layout="layout"
        :name="(key) => member(key).display_name"
        :color="color"
        @pair="(a, b) => $emit('pair', a, b)"
      />
      <ul class="cluster legend">
        <li v-for="id in circles.slice(0, SERIES.length)" :key="id" class="cluster">
          <i :style="{ background: color(id) }" />{{ circleName(id) }}
        </li>
        <li v-if="nodes.some((n) => n.is_isolated)" class="cluster">
          <i :style="{ background: NEUTRAL }" />没有互动
        </li>
      </ul>
    </PageSection>

    <PageSection title="整个群的关系" note="按全部关系计算，不受上面“至少来往几次”的影响。">
      <StatRow>
        <StatTile
          label="发言的人"
          :value="summary.node_count ?? 0"
          :note="summary.isolated_node_count ? `${summary.isolated_node_count} 人没有和别人互动` : null"
        />
        <StatTile label="自动分出的圈子" :value="summary.community_count ?? 0" />
        <StatTile label="有来往的组合" :value="formatPercent(summary.density ?? 0)" note="网络密度" />
        <StatTile label="有来有回" :value="formatPercent(summary.reciprocity ?? 0)" note="双向互惠率" />
        <StatTile label="抱团程度" :value="formatNumber(summary.avg_clustering ?? 0, 3)" note="平均聚类系数，最高为 1" />
      </StatRow>
    </PageSection>

    <div class="columns">
      <PageSection title="谁最关键" note="“影响力”看被多少活跃的人找，“桥梁”看是否连着不同的人群。">
        <el-table :data="nodes.slice(0, 15)" row-key="member_key">
          <el-table-column label="成员" min-width="120">
            <template #default="{ row }"><MemberName :member="member(row.member_key)" plain /></template>
          </el-table-column>
          <el-table-column prop="weighted_out_degree" label="找别人" width="78" align="right" sortable />
          <el-table-column prop="weighted_in_degree" label="被人找" width="78" align="right" sortable />
          <el-table-column prop="pagerank" label="影响力" width="78" align="right" sortable>
            <template #default="{ row }">{{ formatPercent(row.pagerank) }}</template>
          </el-table-column>
          <el-table-column prop="betweenness" label="桥梁" width="76" align="right" sortable>
            <template #default="{ row }">{{ formatNumber(row.betweenness, 3) }}</template>
          </el-table-column>
          <el-table-column label="圈子" width="78">
            <template #default="{ row }">{{ circleName(row.community_id) }}</template>
          </el-table-column>
        </el-table>
      </PageSection>
      <PageSection title="最强的关系" note="点一行看两个人的详情。">
        <RankList
          :id="(e) => `${e.source}-${e.target}`"
          :items="strongest"
          :value="(e) => e.weight"
          :text="weightText"
          :action="() => '看这两个人的详情'"
          @open="$emit('pair', $event.source, $event.target)"
        >
          <template #default="{ item }">
            <MemberName :member="member(item.source)" plain />
            {{ item.directed === false ? "和" : "→" }}
            <MemberName :member="member(item.target)" plain />
          </template>
        </RankList>
      </PageSection>
    </div>
  </div>
</template>

<style scoped>
.pick {
  width: 160px;
}
.pick--small {
  width: 130px;
}
.legend {
  margin: 0;
  padding: 0;
  list-style: none;
  color: var(--ink-2);
  font-size: 13px;
}
.legend i {
  width: 10px;
  height: 10px;
  border-radius: 50%;
}
.legend li {
  gap: 6px;
}
</style>
