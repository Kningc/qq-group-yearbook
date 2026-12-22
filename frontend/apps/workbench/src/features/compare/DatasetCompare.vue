<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type CompareDatasetsResponse, type DatasetDto } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText, formatNumber, formatPercent } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import ComparabilityChecks from "./ComparabilityChecks.vue";
import { toCompareScope } from "./evidence";
import MetricDeltas from "./MetricDeltas.vue";
import RhythmCompare from "./RhythmCompare.vue";

const store = useWorkbenchStore();
const catalog = ref<{ group_id: string; group_name: string; datasets: DatasetDto[] }[]>([]);
const datasetA = ref("");
const datasetB = ref("");
const result = ref<CompareDatasetsResponse | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);
let seq = 0;

const all = computed(() => catalog.value.flatMap((g) => g.datasets));
const ready = computed(
  () => Boolean(datasetA.value && datasetB.value) && datasetA.value !== datasetB.value,
);
const nameA = computed(() => (result.value ? `A · ${sideName("side_a")}` : "A"));
const nameB = computed(() => (result.value ? `B · ${sideName("side_b")}` : "B"));

function sideName(side: "side_a" | "side_b"): string {
  const s = result.value?.[side];
  if (!s) return "";
  return result.value?.same_group ? s.dataset_name : s.group_name;
}

const CONCENTRATION = [
  { key: "top1_share", name: "发言最多的 1 人占比" },
  { key: "top3_share", name: "前 3 人占比" },
  { key: "top10_share", name: "前 10 人占比" },
  { key: "pareto_member_share", name: "贡献 80% 发言所需的人数占比" },
] as const;

/** The two sides line by line; group totals only, never a member. */
const summary = computed(() => {
  const res = result.value;
  if (!res) return [];
  const row = (name: string, text: (s: CompareDatasetsResponse["side_a"]) => string) => ({
    name,
    a: text(res.side_a),
    b: text(res.side_b),
  });
  return [
    row("数据集", (s) => s.dataset_name),
    row("时间范围", (s) => `${s.first_date ?? "无"} 至 ${s.last_date ?? "无"}（${s.span_days} 天）`),
    ...CONCENTRATION.map((c) => row(c.name, (s) => formatPercent(s.concentration[c.key]))),
    row("发言集中度（基尼系数）", (s) => formatNumber(s.concentration.gini, 3)),
  ];
});

async function loadCatalog(): Promise<void> {
  error.value = null;
  loading.value = true;
  try {
    const groups = await api.listGroups();
    const lists = await Promise.all(groups.map((g) => api.listDatasets(g.group_id)));
    catalog.value = groups.map((g, i) => ({
      group_id: g.group_id,
      group_name: g.group_name,
      datasets: lists[i],
    }));
    const ids = all.value.map((d) => d.dataset_id);
    datasetA.value =
      store.activeDatasetId && ids.includes(store.activeDatasetId)
        ? store.activeDatasetId
        : (ids[0] ?? "");
    const own = catalog.value.find((g) =>
      g.datasets.some((d) => d.dataset_id === datasetA.value),
    );
    // Prefer another group as the default counterpart; fall back to the same group.
    datasetB.value =
      catalog.value.find((g) => g !== own && g.datasets.length)?.datasets[0].dataset_id ??
      ids.find((id) => id !== datasetA.value) ??
      "";
  } catch (err) {
    error.value = errorText(err);
  } finally {
    loading.value = false;
  }
}

async function run(): Promise<void> {
  if (!ready.value) return;
  const current = ++seq;
  loading.value = true;
  error.value = null;
  try {
    const res = await api.compareDatasets({
      dataset_a: datasetA.value,
      dataset_b: datasetB.value,
      interaction_scope: toCompareScope(store.filters.interactionScope),
      timezone: store.filters.timezone,
    });
    if (current === seq) result.value = res;
  } catch (err) {
    if (current !== seq) return;
    result.value = null;
    error.value = errorText(err);
  } finally {
    if (current === seq) loading.value = false;
  }
}

function retry(): void {
  void (catalog.value.length ? run() : loadCatalog());
}

watch(
  () => [datasetA.value, datasetB.value, store.filters.interactionScope, store.filters.timezone],
  () => {
    result.value = null;
    void run();
  },
);
void loadCatalog();
</script>

<template>
  <div class="page-stack">
    <PageSection title="选两份数据集">
      <el-alert type="info" :closable="false" show-icon data-testid="isolation" title="两边的成员互相隔离：只比较群的汇总数字，不匹配成员，也不显示名单和原文。" />
      <div class="cluster cluster--end">
        <label class="labelled">
          数据集 A
          <el-select v-model="datasetA" aria-label="数据集 A" class="pick">
            <el-option-group v-for="g in catalog" :key="g.group_id" :label="g.group_name">
              <el-option v-for="d in g.datasets" :key="d.dataset_id" :value="d.dataset_id" :label="d.name" />
            </el-option-group>
          </el-select>
        </label>
        <label class="labelled">
          数据集 B
          <el-select v-model="datasetB" aria-label="数据集 B" class="pick">
            <el-option-group v-for="g in catalog" :key="g.group_id" :label="g.group_name">
              <el-option v-for="d in g.datasets" :key="d.dataset_id" :value="d.dataset_id" :label="d.name" />
            </el-option-group>
          </el-select>
        </label>
      </div>
      <p v-if="!loading && !error && !ready" class="note">
        {{ all.length < 2 ? "至少需要两份数据集才能对比。" : "请选择两份不同的数据集。" }}
      </p>
    </PageSection>

    <ErrorNotice :message="error" :retry="retry" />
    <el-skeleton v-if="loading && !result" animated :rows="8" />

    <template v-if="result">
      <PageSection
        :title="result.same_group ? '同一个群的两份数据集' : '两个不同的群'"
        :note="
          result.same_group
            ? `共有 ${result.shared_import_count} 份导入、${(result.shared_message_count ?? 0).toLocaleString()} 条消息，时间重叠 ${result.overlap_days} 天。`
            : null
        "
        data-testid="sides"
      >
        <el-table :data="summary">
          <el-table-column prop="name" label="项目" min-width="180" />
          <el-table-column prop="a" :label="nameA" min-width="200" />
          <el-table-column prop="b" :label="nameB" min-width="200" />
        </el-table>
      </PageSection>
      <ComparabilityChecks :checks="result.checks" label-a="A" label-b="B" />
      <MetricDeltas :metrics="result.metrics" :composition="result.composition" label-a="A" label-b="B" />
      <div class="columns">
        <RhythmCompare title="一天里的分布" axis="hour" measure="share" :data="result.hours" label-a="A" label-b="B" />
        <RhythmCompare title="一周里的分布" axis="weekday" measure="share" :data="result.weekdays" label-a="A" label-b="B" />
      </div>
    </template>
  </div>
</template>

<style scoped>
.pick {
  width: 300px;
}
</style>
